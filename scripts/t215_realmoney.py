# -*- coding: utf-8 -*-
"""T-215 п.3, the last open piece: the REAL-MONEY profile of a passported
champion. Does the passport survive the broker the money would actually go to?

WHAT IS DIFFERENT AT THE REAL BROKER. Every passport so far was issued on the
lab's conditions: BrokerR demo ticks, leverage 1:500, and an engine that
models no slippage at all. Alfa-Forex differs in three ways that are already
MEASURED (nothing here re-measures them):

  * SPREAD. The 04.09 day snapshot (docs/reports/T161_alfa_day_spreads.txt,
    200 rounds per symbol) gives Alfa's median spread per symbol. The tape the
    lab runs on carries BrokerR's own spread, so the honest stress is the
    DIFFERENCE, not the whole Alfa number: pad = max(0, alfa - tape) + 0.3.
  * SLIPPAGE. The engine has none; T-155 measured p90 = 0.30 pips on 38 EURUSD
    fills. A cost the engine cannot model as a delay is charged as spread -
    that is the 0.3 above, and it is the reason the pad never goes below 0.3
    even on a symbol where the tape is already wider than Alfa.
  * LEVERAGE. The lab runs 1:500; the Alfa demo account is 1:40. Leverage
    changes nothing about fills - it only decides when the broker force-closes
    the account, so it enters as --account-leverage on the real-money arm and
    is judged through the stop-out flag.

THREE SYMBOLS GET NO ARM. CADCHF, CADJPY and NZDCAD have NO QUOTE at Alfa
(dead book, same snapshot). They are skipped with that reason printed - a pad
invented for a symbol nobody will trade there is a number that looks like
evidence and is not.

WHAT IS JUDGED. Per symbol the two arms go through scripts/verdict_table.py
(paired verdict in BOTH window-edge extremes, income and floor decomposed,
trades), and then the real-money RESULT CARD goes through the passport judge
itself (scripts/champion_judge.judge_card, profile lab-4y) - the whole point
of the study is not "is it worse" (a cost is always worse) but "is it still a
champion by the same judge".

PREDICTION, written BEFORE the run (see PREDICTION below, printed at the head
of the report).

Usage:
    python -X utf8 scripts/t215_realmoney.py --pads            # the pad table only
    python -X utf8 scripts/t215_realmoney.py --dry             # the plan, no farm
    python -X utf8 scripts/t215_realmoney.py --mini            # EURUSD, both arms
    python -X utf8 scripts/t215_realmoney.py --mini --verify    # judge the mini
    python -X utf8 scripts/t215_realmoney.py                   # every passported symbol
    python -X utf8 scripts/t215_realmoney.py --report
"""
import argparse
import glob
import io
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)
from python_bridge.catalog import cardfile  # noqa: E402  (T-231: cards may be .json.gz)
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

DATE_FROM, DATE_TO = "2022-06-01", "2026-07-15"
DEPOSIT = 90_000
STUDY = "t215_realmoney"

# the lab's own leverage (side_lot_sweep, t214_reselect) vs the Alfa demo one
LAB_LEVERAGE = 500
REAL_LEVERAGE = 40

# T-155: the engine models no slippage; p90 was 0.30 pips on 38 EURUSD fills,
# so it is charged as spread. Floor of the pad, never subtracted away.
SLIPPAGE_PIPS = 0.3

# --profile (06.09, operator: «назови кандидатов для BrokerRа»). "alfa" is the
# original real-money profile: Alfa spread pad + slippage, leverage 1:40, only the
# symbols Alfa quotes. "robo": the tape IS BrokerR, so the pad is the slippage
# alone, leverage stays 1:500 and every passported symbol has an arm. The arm is
# still called "realmoney" so the report, the judge and t215_plank read both.
PROFILE = "alfa"

# --extra-arm (T-234 п.3, 06.09): a third arm = the realmoney config plus ONE
# lever, judged paired against the realmoney arm. cbm2 = close the basket once
# its floating net is +2 $ (T-150: hangs 7/8 fewer on 8 WF campaigns, turnover x2).
def _floor_scaled(k: float):
    """T-242: a MONEY STOP scaled by the leg's own floor: each side's basket is
    cut when its floating, net of closing costs, reaches k x the leg's
    floor_curve from the plank of the current profile. Resolved per symbol at
    arm-build time, so the arm is a rule, not a number.

    REQUIRES the engine's stop semantics for a negative threshold (T-242 p.1).
    Measured 07.09 08:20 on the engine as it stood: a negative
    close_basket_at_floating_money closes AT ONCE, not at the loss - one week
    of EURUSD gave 58 618 trades against 7 for the base (the trigger price
    lies on the losing side and the ">= trigger" comparison is true from the
    first tick). The registry line "negative threshold is lawful" (T-151)
    described the validator, not a stop. Do not run these arms before the
    engine flips the comparison for X < 0 and the determinism gate is green."""
    def fields(symbol: str) -> dict:
        floor = plank_floor(symbol)
        if floor is None:
            return None                       # no plank row: the leg gets no such arm
        thr = round(k * floor, 2)
        return {"close_basket_at_floating_money_base_buy": thr,
                "close_basket_at_floating_money_base_sell": thr}
    fields.rule = "%.2f x пол ноги (планка профиля)" % k
    return fields


def plank_floor(symbol: str) -> float:
    """floor_curve of the leg from the plank JSON of the current profile."""
    name = {"robo": "T215_plank_robo.json", "cent": "T215_plank_cent.json"}.get(PROFILE, "T215_plank_realmoney.json")
    path = os.path.join(ROOT, "docs", "reports", name)
    with open(path, encoding="utf-8") as f:
        for leg in json.load(f):
            if isinstance(leg, dict) and leg.get("symbol") == symbol.upper() and leg.get("floor_curve"):
                return float(leg["floor_curve"])
    print("[realmoney] в планке %s нет пола для %s - рука по полу для этой ноги не строится" % (name, symbol))
    return None


EXTRA_ARM_FIELDS = {
    "cbm2": {"close_basket_at_floating_money_base_buy": 2.0, "close_basket_at_floating_money_base_sell": 2.0},
    # T-260: ПРОБНЫЙ РЕЖИМ - идея оператора о починке завала в единственной форме,
    # которую сегодня умеет движок: при достижении глубины на теневой сетке шаг
    # колена расширяется, мультипликатор лота уменьшается. probe3 - как задумано в
    # коде (порог 3 колена), probe12 - порог, при котором срабатывание вообще
    # начинает отличать трудный участок от обычного времени (T260_probe_schedule_sweep).
    "probe3": {"use_probe": True, "probe_level_threshold": 3, "probe_cut_multiplier": 0.5},
    "probe12": {"use_probe": True, "probe_level_threshold": 12, "probe_cut_multiplier": 0.5},
    "mstop50": _floor_scaled(-0.5),       # T-242: money stop at half the leg's floor, per side
    "mstop100": _floor_scaled(-1.0),      # T-242: money stop at the whole floor, per side
}
EXTRA_ARMS: tuple = ()
CATALOG_PREFIX = "T215_REALMONEY"
# T-476: the money world of the arms. "static" - the registry's world (the account valued at the
# spec-date rate, supervisor_worker.py:675); "fast" - every deal at its own rate, the floor and the
# hourly curves at every tick's (T-465), the world closest to the live bot and the broker. The
# trade path is the same; the fast cards go to their own catalogs (<prefix>FAST) so the static
# ones stay as they are.
WORLD = "static"
WORLD_FLAGS = {"static": [], "fast": ["--conversion-mode", "fast"]}


def set_world(name: str) -> None:
    global WORLD, CATALOG_PREFIX, REPORT_TXT
    if name not in WORLD_FLAGS:
        raise SystemExit("[realmoney] мир %r: только static или fast" % name)
    WORLD = name
    if name != "static":
        CATALOG_PREFIX = CATALOG_PREFIX + name.upper()
        REPORT_TXT = REPORT_TXT[:-len(".txt")] + "_" + name + ".txt"


def set_profile(name: str) -> None:
    global PROFILE, REAL_LEVERAGE, CATALOG_PREFIX, REPORT_TXT
    name = (name or "alfa").lower()
    if name not in ("alfa", "robo", "cent"):
        raise SystemExit("[realmoney] профиль %r: только alfa, robo или cent" % name)
    PROFILE = name
    if name == "robo":
        REAL_LEVERAGE = LAB_LEVERAGE
        CATALOG_PREFIX = "T215_ROBO"
        REPORT_TXT = os.path.join(ROOT, "docs", "reports", "T215_robo.txt")
    elif name == "cent":
        # T-246 п.3: the BrokerR ProCent account. Same tape (BrokerR), same
        # leverage 1:500 and contract 100 000 (probed 07.09 19:35), but the
        # cent account quotes a WIDER book than ECN: the pad is the cent
        # snapshot minus the tape plus the slippage, exactly the Alfa recipe.
        REAL_LEVERAGE = LAB_LEVERAGE
        CATALOG_PREFIX = "T215_CENT"
        REPORT_TXT = os.path.join(ROOT, "docs", "reports", "T215_cent.txt")
    else:
        REAL_LEVERAGE = 40
        CATALOG_PREFIX = "T215_REALMONEY"
        REPORT_TXT = os.path.join(ROOT, "docs", "reports", "T215_realmoney.txt")

# docs/reports/T161_alfa_day_spreads.txt - 2026-09-04 11:10, AlfaForexRU-Real,
# 200 rounds per symbol, median spread in pips
ALFA_MEDIAN_PIPS = {
    "AUDCAD": 2.2, "AUDNZD": 5.5, "EURCAD": 4.6, "EURCHF": 2.1, "EURGBP": 2.0,
    "EURUSD": 1.4, "GBPCHF": 4.0, "GBPJPY": 4.6, "GBPUSD": 2.1, "NZDUSD": 2.6,
    "USDCAD": 2.1, "USDCHF": 2.0,
}
# docs/reports/T161_cent_day_spreads.txt - 2026-09-07 18:37, BrokerR-Pro (ProCent),
# 200 rounds per symbol, median spread in pips (T-246 п.2). Every passported
# symbol is quoted: the cent book has no dead pairs.
CENT_MEDIAN_PIPS = {
    "AUDCAD": 1.8, "AUDNZD": 2.3, "CADCHF": 1.6, "CADJPY": 3.2, "EURCAD": 1.9,
    "EURCHF": 1.3, "EURGBP": 1.0, "EURUSD": 1.3, "GBPCHF": 1.5, "GBPJPY": 2.2,
    "GBPUSD": 1.3, "NZDCAD": 1.7, "NZDUSD": 1.3, "USDCAD": 1.6, "USDCHF": 1.2,
    "XAUUSD": 2.0,
}


def broker_pips() -> tuple:
    """(median-spread table, label, snapshot date) of the profile whose book is
    stressed on top of the tape; robo has none - the tape IS the book."""
    if PROFILE == "cent":
        return CENT_MEDIAN_PIPS, "цент", "07.09"
    return ALFA_MEDIAN_PIPS, "BrokerA", "04.09"


DEAD_BOOK = {
    "CADCHF": "нет котировки у Альфы (мёртвая книга, снимок 04.09)",
    "CADJPY": "нет котировки у Альфы (мёртвая книга, снимок 04.09)",
    "NZDCAD": "нет котировки у Альфы (мёртвая книга, снимок 04.09)",
}

TAPE_CACHE = os.path.join(ROOT, "docs", "reports", "T215_tape_spreads.json")
REPORT_TXT = os.path.join(ROOT, "docs", "reports", "T215_realmoney.txt")

# T-246 п.3, written 07.09 21:40 BEFORE the cent arms ran (rule: predict, then measure).
CENT_PREDICTION = [
    "ПРЕДСКАЗАНИЕ ДО ПРОГОНА (записано 07.09 21:40, до чисел, T-246 п.3):",
    "  пад цента 1.3-1.5 пипса против 0.3 у Робо-ECN, плечо и контракт те же -> та же карточка",
    "  на той же ленте: пол (floor_curve) хуже Робо на 3-10% (лестница глубже на пад x колен),",
    "  доход/год ниже на 10-25% (каждый круг платит 1.0-1.2 пипса сверху; у EURUSD с тейком",
    "  в единицы пипсов - ближе к 25%, у EURCAD с широким тейком - ближе к 10%);",
    "  капитал so50 четырёх ног суммой 14 000-15 500 $ против 13 425 у Робо; паспорт (оба",
    "  крыла в плюсе каждый год) выживает у всех четырёх - пад не меняет знак года.",
]

PREDICTION = [
    "ПРЕДСКАЗАНИЕ ДО ПРОГОНА (записано до чисел, T-215 п.3):",
    "  1. Паспорт выживает у 5-8 символов из 9; главная причина отказа -",
    "     no_dead_side: шире спред -> тейк дальше -> корзина живёт дольше 180 дн.",
    "  2. Пол растёт у 8-9 символов из 9, на 5-40%; доход падает у всех 9, так",
    "     что парно рука realmoney ПРОИГРЫВАЕТ контролю у 8-9 из 9 - это цена,",
    "     а не рычаг, и вопрос только в том, переживает ли её паспорт.",
    "  3. Стоп-аут при 1:40 не случится ни у одного: пол чемпионов 1-7 тыс.",
    "     против депозита 90 000, а маржа 30 уровней по 0.01-0.05 лота при 1:40",
    "     это сотни долларов, не десятки тысяч.",
    "  4. Пад по символам 1.1-4.5 пипса; самый тяжёлый EURCAD (BrokerA 4.6),",
    "     самый лёгкий EURUSD/EURGBP.",
]


# --- the tape's own spread ----------------------------------------------------

def pip_size_of(symbol: str, root: str = None) -> float:
    """pip from tick_cache/pip_sizes.json; JPY pairs are 0.01, the rest 0.0001."""
    root = root or ROOT
    path = os.path.join(root, "tick_cache", "pip_sizes.json")
    try:
        sizes = json.load(io.open(path, encoding="utf-8"))
    except (OSError, ValueError):
        sizes = {}
    v = sizes.get(symbol.upper())
    if v:
        return float(v)
    return 0.01 if "JPY" in symbol.upper() else 0.0001


def tape_slice(symbol: str, root: str = None) -> str:
    """The LONGEST local slice starting at DATE_FROM - the tape the run itself
    will read, so its spread is the one the champion actually paid."""
    root = root or ROOT
    best = None
    for p in glob.glob(os.path.join(root, "tick_cache", "%s_%s_*.parquet" % (symbol, DATE_FROM))):
        if p.endswith("_rates.parquet"):
            continue
        parts = os.path.basename(p).split("_")
        if len(parts) < 3 or len(parts[2]) != 10:
            continue
        key = (parts[2], os.path.getsize(p))
        if best is None or key > best[0]:
            best = (key, p)
    return best[1] if best else ""


def _median_spread_pips(path: str, pip: float, tick_stride: int, max_groups: int) -> tuple:
    """(median pips, samples): row groups spread evenly over the window, every
    `tick_stride`-th tick inside each - a stratified sample, so a spread SEAM
    (scripts/spread_seam.py) cannot hide in an unread half of the window."""
    import numpy as np
    import pyarrow.parquet as pq
    f = pq.ParquetFile(path)
    n = f.metadata.num_row_groups
    step = max(1, n // max(1, max_groups))
    chunks = []
    for i in range(0, n, step):
        t = f.read_row_group(i, columns=["bid", "ask"])
        bid = t.column("bid").to_numpy(zero_copy_only=False)[::tick_stride]
        ask = t.column("ask").to_numpy(zero_copy_only=False)[::tick_stride]
        s = (ask - bid) / pip
        s = s[np.isfinite(s) & (s >= 0.0)]
        if s.size:
            chunks.append(s)
    if not chunks:
        return 0.0, 0
    allv = np.concatenate(chunks)
    return float(np.median(allv)), int(allv.size)


def tape_spread_pips(symbol: str, root: str = None, refresh: bool = False,
                     tick_stride: int = 1000, max_groups: int = 24,
                     cache_path: str = None) -> dict:
    """{"median_pips", "samples", "slice", "pip"} for the local tape, cached in
    docs/reports/T215_tape_spreads.json (the cache is written under the SCRIPT's
    own tree even when the ticks are read from another one)."""
    symbol = symbol.upper()
    cache_path = cache_path or TAPE_CACHE
    cache = {}
    if os.path.exists(cache_path):
        try:
            cache = json.load(io.open(cache_path, encoding="utf-8"))
        except (OSError, ValueError):
            cache = {}
    if not refresh and symbol in cache:
        return cache[symbol]
    path = tape_slice(symbol, root)
    if not path:
        raise SystemExit("[realmoney] %s: локальной ленты %s_%s_*.parquet нет - "
                         "пад посчитать не из чего" % (symbol, symbol, DATE_FROM))
    pip = pip_size_of(symbol, root)
    med, n = _median_spread_pips(path, pip, tick_stride, max_groups)
    rec = {"median_pips": round(med, 3), "samples": n, "slice": os.path.basename(path),
           "pip": pip, "tick_stride": tick_stride, "max_groups": max_groups}
    cache[symbol] = rec
    os.makedirs(os.path.dirname(cache_path), exist_ok=True)
    io.open(cache_path, "w", encoding="utf-8").write(json.dumps(cache, ensure_ascii=False, indent=1))
    return rec


def pad_pips(alfa_pips: float, tape_pips: float, slippage: float = SLIPPAGE_PIPS) -> float:
    """The pad the real-money arm carries: what Alfa charges ON TOP of what the
    tape already charges, plus the slippage the engine cannot model.

    max(0, ...) and not the raw difference: a tape WIDER than Alfa does not buy
    the config a discount it never had - it only means the spread stress is
    already in the baseline, and what is left to add is the slippage."""
    return round(max(0.0, float(alfa_pips) - float(tape_pips)) + float(slippage), 2)


def pad_table(symbols: list, root: str = None, refresh: bool = False,
              tick_stride: int = 1000, max_groups: int = 24) -> list:
    rows = []
    for sym in symbols:
        sym = sym.upper()
        if PROFILE == "robo":
            t = tape_spread_pips(sym, root, refresh, tick_stride, max_groups)
            rows.append({"symbol": sym, "tape": t["median_pips"], "alfa": None, "pad": SLIPPAGE_PIPS,
                         "samples": t["samples"], "slice": t["slice"]})
            continue
        pips, label, stamp = broker_pips()
        if PROFILE == "alfa" and sym in DEAD_BOOK:
            rows.append({"symbol": sym, "skip": DEAD_BOOK[sym]})
            continue
        if sym not in pips:
            rows.append({"symbol": sym, "skip": "нет в снимке спредов (%s %s)" % (label, stamp)})
            continue
        t = tape_spread_pips(sym, root, refresh, tick_stride, max_groups)
        rows.append({"symbol": sym, "tape": t["median_pips"], "alfa": pips[sym],
                     "pad": pad_pips(pips[sym], t["median_pips"]),
                     "samples": t["samples"], "slice": t["slice"]})
    return rows


def pad_table_text(rows: list) -> str:
    label = broker_pips()[1]
    L = [("ПАД СПРЕДА: лента и есть BrokerR - пад равен слиппеджу" if PROFILE == "robo" else
          "ПАД СПРЕДА: сколько пипсов добавить ленте, чтобы получить книгу «%s»" % label),
         "%-8s %10s %10s %8s %9s  %s" % ("символ", "лента", label, "пад", "выборка", "срез ленты")]
    for r in rows:
        if r.get("skip"):
            L.append("%-8s %10s %10s %8s %9s  %s" % (r["symbol"], "-", "-", "нет", "-", r["skip"]))
            continue
        L.append("%-8s %10.2f %10s %8.2f %9d  %s"
                 % (r["symbol"], r["tape"], ("%.2f" % r["alfa"]) if r.get("alfa") is not None else "-",
                    r["pad"], r["samples"], r["slice"]))
    L.append("пад = max(0, %s - лента) + %.1f пипса слиппеджа (T-155, p90 0.30 на 38 сделках);"
             % (label, SLIPPAGE_PIPS))
    L.append("лента - медиана (ask - bid) по стратифицированной выборке локального среза.")
    return "\n".join(L) + "\n"


# --- the arms -----------------------------------------------------------------

#: profile -> the broker book whose stop-out level the profile's account has. The cent
#: account is BrokerR (same broker, same terms probe); the probe knows two books only.
PROFILE_BOOK = {"alfa": "alfa", "robo": "robo", "cent": "robo"}


def stop_out_percent() -> float:
    """The stop-out level of the current profile's book, from t268.broker_terms (the
    terminal probe, T-488). Until 30.09 flags_for hard-coded 50 for every profile, and the
    alfa profile (Alfa stops out at 81%) was judged with an optimistic survival (T-503).
    An unknown profile or a missing probe refuses: a silent 50 is the defect itself."""
    book = PROFILE_BOOK.get(PROFILE)
    if book is None:
        raise SystemExit("[realmoney] профиль %r: книга брокера неизвестна, стоп-аут взять неоткуда "
                         "(знаю %s)" % (PROFILE, ", ".join(sorted(PROFILE_BOOK))))
    import t268_mutual_aid as t268
    return float(t268.broker_terms(book)["stop_out"])


def flags_for(arm: str, deposit: int = DEPOSIT) -> list:
    """The lab's own flag set (side_lot_sweep/t214_reselect), with ONE thing
    changed on the real-money arm: the account leverage. Everything else stays
    identical, or the two arms would differ in more than the profile.

    The stop-out level is the PROFILE's book (both arms): it is a term of the
    account the profile stands for, like the spread book, not a lever of one arm."""
    lev = REAL_LEVERAGE if arm.startswith("realmoney") else LAB_LEVERAGE
    return ["--interleaved", "--use-ledger-sweep", "--check-stop-out",
            "--truncate-at-stop-out", "--enable-swap", "--enable-commission",
            "--delay-min-ms", "0", "--delay-max-ms", "0",
            "--account-leverage", str(lev), "--stop-out-level-percent", "%g" % stop_out_percent(),
            "--reference-deposit", str(deposit), "--grace-period-days", "21"] + WORLD_FLAGS[WORLD]


def arm_groups(todo: list, deposit: int = DEPOSIT) -> list:
    """Руки, сгруппированные ПО НАБОРУ ФЛАГОВ: [(флаги, [руки])].

    ПОЧЕМУ ЭТО ЗДЕСЬ (08.09, оператор: «столько сил положено в скорость фермы, и
    спотыкаемся о мелочь»). Подача шла по ОДНОЙ руке на вызов, потому что руки
    различаются рабочим флагом - плечом счёта. Но различаются они им только на
    профиле alfa: там control идёт с лабораторным плечом, а все realmoney-руки с
    боевым; на robo и cent плечо у всех одно, то есть наборов флагов ровно один, а
    подавали всё равно по одной. Символ отдавал ферме одно задание, сколько бы рук
    ни ждало: 120 ядер и 170 ГБ свободной памяти стояли при пяти воркерах.
    Группировка сохраняет главное свойство прежней схемы - карточка каждой руки
    несёт ФЛАГИ, С КОТОРЫМИ она считалась, потому что внутри группы они одинаковы.
    """
    groups: dict = {}
    for arm in todo:
        groups.setdefault(tuple(flags_for(arm, deposit)), []).append(arm)
    return [(flags, arms) for flags, arms in groups.items()]


def arms_for(base: dict, pad: float, symbol: str = None) -> dict:
    """control = the champion as the lab runs it; realmoney = the same config
    with the spread pad. spread_pad_pips is a WHOLE-CONFIG field (there is no
    per-side variant in SupervisorConfig): the engine widens bid and ask by
    pad/2 each around a fixed mid (engine/spread_prep), so buy and sell pay it
    equally and a round trip pays the full pad."""
    symbol = symbol or base.get("symbol")
    base = {k: v for k, v in base.items() if k != "symbol"}
    if pad <= 0.0:
        raise SystemExit("[realmoney] пад %.2f - рука realmoney была бы копией контроля" % pad)
    arms = {"control": dict(base), "realmoney": dict(base, spread_pad_pips=float(pad))}
    for extra in EXTRA_ARMS:
        fields = EXTRA_ARM_FIELDS[extra]
        if callable(fields):                      # a per-leg rule (T-242), not a constant
            fields = fields(symbol)
            if fields is None:
                continue
        arms["realmoney_" + extra] = dict(arms["realmoney"], **fields)
    return arms


def catalog_dir(symbol: str, run_id8: str) -> str:
    """Per champion, not just per symbol: a re-selected champion must not
    resume into the previous one's cards (side_lot_sweep's _p<run_id> rule)."""
    return os.path.join(ROOT, "run_catalog", "%s_%s__p%s" % (CATALOG_PREFIX, symbol.upper(), run_id8))


def pending_arms(cat: str, arms: dict, fingerprints: dict = None,
                 accept_unfingerprinted: bool = False) -> list:
    """Arms whose card is NOT in the catalog yet - the resume unit. Checked
    here as well as inside dispatch_configs, because a fully-computed symbol
    should not pay a remote preflight to be told there is nothing to do.

    With `fingerprints` ({arm: fp} of the CURRENT inputs, row_fingerprints) an
    existing card counts as done only when the manifest recorded the same
    fingerprint for it (T-503): a stale card is pending again, and a card with no
    recorded fingerprint refuses unless accept_unfingerprinted."""
    if fingerprints is None:
        return [a for a in sorted(arms) if not os.path.exists(os.path.join(cat, "%s.json" % a))]
    status = arm_status(cat, fingerprints)
    bare = sorted(a for a, s in status.items() if s == "bare")
    if bare and not accept_unfingerprinted:
        raise SystemExit(refuse_unfingerprinted(cat, bare))
    return [a for a in sorted(status) if status[a] in ("todo", "stale")]


# --- the resume fingerprint (T-503, 30.09) --------------------------------------
# Until 30.09 the resume unit was the arm NAME: a realmoney.json computed with pad 0.3
# counted as done for pad 1.7, and write_manifest then stamped pad 1.7 and the new
# config over the old card - the report and the passport judge attributed the new
# inputs to a number computed with the old ones. The fingerprint is the hash of
# everything that makes the card what it is; it lives in the catalog manifest because
# the cards themselves are written by the dispatcher.

def arm_fingerprint(cfg: dict, flags: list, date_to: str, pad: float, deposit: int,
                    profile: str = None, date_from: str = None) -> str:
    """sha1 of a canonical JSON of (arm config, worker flags, window, pad, deposit, profile)."""
    import hashlib
    blob = json.dumps({"config": cfg, "flags": [str(x) for x in flags],
                       "window": [date_from or DATE_FROM, date_to], "pad": float(pad),
                       "deposit": int(deposit), "profile": profile or PROFILE},
                      sort_keys=True, separators=(",", ":"), ensure_ascii=True, default=str)
    return hashlib.sha1(blob.encode("ascii")).hexdigest()


def row_fingerprints(row: dict) -> dict:
    """{arm: fingerprint} of a plan row, with the flags each arm will actually run with."""
    return {a: arm_fingerprint(cfg, flags_for(a, row["deposit"]), row["date_to"], row["pad"],
                               row["deposit"])
            for a, cfg in row["arms"].items()}


def _recorded_fingerprints(cat: str) -> dict:
    p = os.path.join(cat, "manifest.json")
    try:
        man = json.load(io.open(p, encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return dict(man.get("fingerprints") or {}) if isinstance(man, dict) else {}


def arm_status(cat: str, fingerprints: dict) -> dict:
    """{arm: todo | done | stale | bare}: no card; card with the same fingerprint; card with
    another fingerprint; card with none recorded (computed before 30.09 or by hand)."""
    rec = _recorded_fingerprints(cat)
    out = {}
    for a, fp in fingerprints.items():
        if not os.path.exists(os.path.join(cat, "%s.json" % a)):
            out[a] = "todo"
        elif not rec.get(a):
            out[a] = "bare"
        else:
            out[a] = "done" if rec[a] == fp else "stale"
    return out


def refuse_unfingerprinted(cat: str, arms: list) -> str:
    return ("[realmoney] %s: карточки %s без отпечатка входов - неизвестно, с каким падом, "
            "конфигом и окном они считались. Пересчитать (убрать карточки) или принять как есть "
            "ключом --accept-unfingerprinted" % (cat, ", ".join(arms)))


def retire_stale(cat: str, arms: list) -> None:
    """Move stale cards aside (evidence, not rubbish): dispatch_configs skips an existing
    card, so a stale one left in place would never be recomputed. The subdirectory is
    invisible to cardfile.card_paths, so the report does not read it as an arm."""
    rec = _recorded_fingerprints(cat)
    for a in arms:
        dest = os.path.join(cat, "stale_%s" % (rec.get(a) or "nofp")[:8])
        for p in (os.path.join(cat, a + ".json"), os.path.join(cat, a + ".json.gz")):
            if os.path.exists(p):
                os.makedirs(dest, exist_ok=True)
                os.replace(p, os.path.join(dest, os.path.basename(p)))


def champion_of(symbol: str, root: str = None) -> dict:
    """The effective champion of a symbol, resolved through scripts/champions.py
    against `root` (a worktree can read the main tree's catalogs read-only)."""
    root = root or ROOT
    from champions import effective
    return effective(symbol,
                     t215=os.path.join(root, "run_catalog", "T215_CHAMPIONS", "champions.json"),
                     t187=os.path.join(root, "run_catalog", "T187_CHAMPIONS", "champions.json"),
                     root=root)


def book_pad(symbol: str, profile: str = None) -> float:
    """Пад спреда ЭТОЙ книги для ЭТОЙ ноги - ОДИН источник на весь проект.

    ЗАЧЕМ ОТДЕЛЬНАЯ ФУНКЦИЯ (17.09.2026, куплено дважды за семнадцать часов). Пад
    считался в каждом драйвере своим способом, и дважды за день он не доехал:
    в 05:20 свип выключения стороны сравнивал чемпиона, платящего спред, с рукой,
    которая его не платит (перепрогон перевернул три вердикта из одиннадцати), а в 22:00
    выяснилось, что семь кандидатов в книгу судились без слиппеджа вовсе - и паспорт
    получил ровно один из семи.

    ДВА ПРАВИЛА, КОТОРЫЕ ЗДЕСЬ СОБРАНЫ ВМЕСТЕ. (1) На robo ЛЕНТА И ЕСТЬ BrokerR,
    поэтому пад равен слиппеджу и от символа не зависит - манифест кампании тут не нужен
    вовсе. (2) На cent и alfa пад берётся из снимка спредов брокера через манифест
    кампании, и у символа вне книги его просто нет; тогда функция ОТКАЗЫВАЕТ (SystemExit
    с символом и книгой), а не возвращает 0.0 (T-503, 30.09).
    """
    prof = (profile or PROFILE or "robo").lower()
    if prof == "robo":
        return float(SLIPPAGE_PIPS)
    # МАНИФЕСТ ВЫБИРАЕТСЯ ГЛОБАЛЬНЫМ ПРОФИЛЕМ, А НЕ АРГУМЕНТОМ. Поймано на себе же
    # через минуту после написания: book_pad('AUDCAD', 'cent') вернула 0.30 - пад робо,
    # - потому что модульный PROFILE стоял на robo, а _manifest_of смотрит на него.
    # Профиль ставится и ВОЗВРАЩАЕТСЯ обратно: помощник не смеет менять состояние
    # вызвавшего его драйвера.
    # НОЛЬ И ОТСУТСТВИЕ - ОТКАЗ, А НЕ 0.0 (T-503, 30.09). До правки любое исключение
    # (нет манифеста, файл не читается) превращалось в 0.0, а champion_config по `pad > 0`
    # молча выкидывал пад - cent и alfa получали бесплатный мир, от которого эта функция
    # и должна была защищать.
    prev = PROFILE
    try:
        set_profile(prof)
        try:
            _eff, cat, man = _manifest_of(symbol.upper(), ROOT)
        except Exception as exc:                               # noqa: BLE001
            raise SystemExit("[realmoney] %s/%s: пад книги не найден (%s: %s)"
                             % (symbol.upper(), prof, type(exc).__name__, exc))
        pad = man.get("pad_pips")
        if pad is None or float(pad) <= 0.0:
            raise SystemExit("[realmoney] %s/%s: пад книги %s в манифесте %s - бесплатный мир не "
                             "подставляется молча" % (symbol.upper(), prof, pad,
                                                      os.path.join(cat, "manifest.json")))
        return float(pad)
    finally:
        if prev and prev != prof:
            set_profile(prev)


def champion_config(symbol: str, profile: str = None, root: str = None) -> dict:
    """Конфиг чемпиона С ПАДОМ КНИГИ ВНУТРИ - то, с чего обязан начинать опыт.

    КАРТОЧКА ЧЕМПИОНА ЛЕЖИТ В КАТАЛОГЕ ПАСПОРТНОЙ КАМПАНИИ, А У КАМПАНИИ ПАД НУЛЕВОЙ.
    Это внутренне согласованный, но БЕСПЛАТНЫЙ мир: кампания сравнивала конфиги между
    собой, и общий ноль ей не мешал. Но всякий, кто берёт оттуда конфиг и судит его
    против профильной карточки или против допуска в книгу, судит бесплатную ленту
    против платной. За 17.09 так вышло трижды - свип стороны, новые ноги, и ещё девять
    драйверов, которые читают ту же карточку напрямую (scripts/cost_world_audit.py
    называет их поимённо).

    Поле symbol из конфига убирается: его ставит подача.
    """
    from python_bridge.catalog import cardfile
    src = champion_of(symbol, root=root)["source"]
    cfg = dict(cardfile.read_json(cardfile.resolve(src))["config"])
    cfg.pop("symbol", None)
    # book_pad refuses a zero or unknown pad itself (T-503), so the pad always travels
    cfg["spread_pad_pips"] = book_pad(symbol, profile)
    return cfg


def require_cert_in(card_path: str, root: str = None, uncertified: bool = False) -> bool:
    """The passport gate, asked of the tree the CARD lives in. champion_judge
    builds the certificate path relative to its own ROOT, so a worktree reading
    the main tree's catalogs would look for the certificate in the wrong place
    and refuse a card that has one."""
    root = os.path.abspath(root or ROOT)
    import champion_judge as cj
    if root == os.path.abspath(ROOT):
        return cj.require_cert(card_path, allow_uncertified=uncertified)
    old_root, old_dir = cj.ROOT, cj.CERT_DIR
    cj.ROOT, cj.CERT_DIR = root, os.path.join(root, "run_catalog", "CHAMPION_CERTS")
    try:
        return cj.require_cert(card_path, allow_uncertified=uncertified)
    finally:
        cj.ROOT, cj.CERT_DIR = old_root, old_dir


def default_symbols(root: str = None) -> list:
    """Every symbol whose EFFECTIVE champion carries a passport (T215 list)."""
    root = root or ROOT
    from champions import all_effective
    rows = all_effective(t215=os.path.join(root, "run_catalog", "T215_CHAMPIONS", "champions.json"),
                         t187=os.path.join(root, "run_catalog", "T187_CHAMPIONS", "champions.json"),
                         root=root)
    return [e["symbol"] for e in rows if e.get("passported")]


def plan(symbols: list, root: str = None, deposit: int = DEPOSIT, uncertified: bool = False,
         refresh: bool = False) -> list:
    """One row per symbol: either a skip with its reason, or everything the
    dispatch needs. The passport gate fires here, before any farm work."""
    root = root or ROOT
    from t215_passport_batch import resolve_date_to
    rows = []
    for sym in [s.upper() for s in symbols]:
        if PROFILE == "alfa" and sym in DEAD_BOOK:
            rows.append({"symbol": sym, "skip": DEAD_BOOK[sym]})
            continue
        if PROFILE != "robo" and sym not in broker_pips()[0]:
            rows.append({"symbol": sym, "skip": "нет в снимке спредов (%s %s)" % broker_pips()[1:]})
            continue
        eff = champion_of(sym, root)
        if not eff.get("source"):
            rows.append({"symbol": sym, "skip": "чемпиона нет ни в T215_CHAMPIONS, ни в T187_CHAMPIONS"})
            continue
        if not eff.get("passported") and not uncertified:
            rows.append({"symbol": sym, "skip": "чемпион без паспорта - профиль меряется на паспортных "
                                                "(или --uncertified)"})
            continue
        require_cert_in(eff["source"], root, uncertified)
        cfg = cardfile.read_json(eff["source"])["config"]
        tape = tape_spread_pips(sym, root, refresh)
        if PROFILE == "robo":
            pad, alfa = SLIPPAGE_PIPS, None       # the tape is BrokerR: slippage is the whole pad
        else:
            pips = broker_pips()[0]                # alfa or cent: the book on top of the tape
            pad, alfa = pad_pips(pips[sym], tape["median_pips"]), pips[sym]
        rows.append({"symbol": sym, "run_id": eff["run_id"], "list": eff["list"],
                     "passported": bool(eff.get("passported")),
                     "source": os.path.relpath(eff["source"], root),
                     "pad": pad, "tape": tape["median_pips"], "alfa": alfa,
                     "tape_samples": tape["samples"], "tape_slice": tape["slice"],
                     "date_to": resolve_date_to(sym, DATE_TO, root),
                     "catalog": catalog_dir(sym, eff["run_id"]),
                     "arms": arms_for(cfg, pad, symbol=sym), "deposit": deposit})
    return rows


def write_manifest(row: dict, fingerprints: dict = None, accepted: tuple = ()) -> str:
    """What the report needs and the result cards do not carry: the config of
    each arm (dispatcher cards keep only flags + payload), the pad, the
    leverage and which champion this was built on.

    `fingerprints` ({arm: fp}) is recorded for every arm except `accepted` - the
    cards kept by --accept-unfingerprinted: they get no fingerprint (it would claim
    inputs nobody knows) and keep the arm config the old manifest had for them."""
    os.makedirs(row["catalog"], exist_ok=True)
    p = os.path.join(row["catalog"], "manifest.json")
    old = {}
    if os.path.exists(p):
        try:
            old = json.load(io.open(p, encoding="utf-8"))
        except (OSError, ValueError):
            old = {}
    arms = {a: cfg for a, cfg in row["arms"].items()}
    for a in accepted:
        if a in (old.get("arms") or {}):
            arms[a] = old["arms"][a]
    if fingerprints is not None:
        fps = dict(old.get("fingerprints") or {})
        fps.update({a: fp for a, fp in fingerprints.items() if a not in accepted})
        old["fingerprints"] = fps
        old["unfingerprinted"] = sorted((set(old.get("unfingerprinted") or []) | set(accepted))
                                        - {a for a in fps if a not in accepted})
    old.update({"symbol": row["symbol"], "run_id": row["run_id"], "list": row["list"],
                "source": row["source"], "pad_pips": row["pad"], "tape_pips": row["tape"],
                "tape_samples": row.get("tape_samples"), "tape_slice": row.get("tape_slice"),
                "alfa_pips": row["alfa"], "deposit": row["deposit"], "date_from": DATE_FROM,
                "date_to": row["date_to"], "slippage_pips": SLIPPAGE_PIPS, "profile": PROFILE,
                "leverage": {"control": LAB_LEVERAGE, "realmoney": REAL_LEVERAGE},
                "arms": arms})
    io.open(p, "w", encoding="utf-8").write(json.dumps(old, ensure_ascii=False, indent=1))
    return p


def run(symbols: list, deposit: int, remote_max_workers: int, root: str = None,
        uncertified: bool = False, dispatch=None, parallel_symbols: int = 4,
        prewarm: bool = True, accept_unfingerprinted: bool = False) -> int:
    """One dispatch call per ARM, because the arms differ in a WORKER FLAG
    (--account-leverage) and dispatch_configs carries one flag list per call.
    Both calls write into the same per-champion catalog, each card keeping the
    flags it actually ran with - which is what the passport judge reads back."""
    from python_bridge.study import dispatch_configs, study_exit
    from python_bridge.fleet_policy import mem_per_worker_for
    dispatch = dispatch or dispatch_configs
    rows = plan(symbols, root, deposit, uncertified)
    # RESUME BY FINGERPRINT (T-503): every catalog is checked BEFORE anything goes to the
    # farm, so a refusal on one symbol does not leave the others half-dispatched.
    fps, refused = {}, []
    for row in rows:
        if row.get("skip"):
            continue
        fps[row["symbol"]] = row_fingerprints(row)
        bare = sorted(a for a, st in arm_status(row["catalog"], fps[row["symbol"]]).items() if st == "bare")
        if bare and not accept_unfingerprinted:
            refused.append(refuse_unfingerprinted(row["catalog"], bare))
    if refused:
        raise SystemExit("\n".join(refused))
    if prewarm and dispatch is dispatch_configs:
        # ПРОГРЕВ ЛЕНТЫ (08.09): диск фермы даёт 178 МБ/с, страничный кэш - 4.0 ГБ/с;
        # вся лента окна весит 21.5 ГБ при 167 ГБ доступной памяти. Один
        # последовательный проход перед подачей снимает дисковый упор со всей
        # кампании. Отказ прогрева - не повод не считать, поэтому он говорит и идёт
        # дальше. На поддельной подаче (тесты) не зовём: ферма там ни при чём.
        try:
            from farm_prewarm import prewarm as _prewarm
            _prewarm(symbols=[r["symbol"] for r in rows if not r.get("skip")])
        except Exception as exc:                              # noqa: BLE001
            print("[прогрев] пропущен: %s: %s" % (type(exc).__name__, exc), flush=True)

    def _one(row: dict) -> tuple:
        res_all, fail_all = {}, {}
        if row.get("skip"):
            print("[realmoney] %s ПРОПУЩЕН: %s" % (row["symbol"], row["skip"]), flush=True)
            return res_all, fail_all
        cat = row["catalog"]
        fp = fps[row["symbol"]]
        status = arm_status(cat, fp)
        todo = pending_arms(cat, row["arms"], fp, accept_unfingerprinted)
        stale = sorted(a for a, st in status.items() if st == "stale")
        accepted = tuple(sorted(a for a, st in status.items() if st == "bare"))
        if stale:
            print("[realmoney] %s: руки %s посчитаны с ДРУГИМИ входами (отпечаток не совпал) - "
                  "старые карточки отложены в stale_*, считаются заново" % (row["symbol"], ", ".join(stale)),
                  flush=True)
            retire_stale(cat, stale)
        if accepted:
            print("[realmoney] %s: руки %s без отпечатка приняты как есть (--accept-unfingerprinted)"
                  % (row["symbol"], ", ".join(accepted)), flush=True)
        print("[realmoney] %s: чемпион %s (%s), профиль %s, пад %.2f пипса (лента %.2f -> %s), "
              "плечо %d -> %d, окно %s..%s"
              % (row["symbol"], row["run_id"], row["list"], PROFILE, row["pad"], row["tape"],
                 ("BrokerA %.2f" % row["alfa"]) if row.get("alfa") is not None else "BrokerR, слиппедж",
                 LAB_LEVERAGE, REAL_LEVERAGE, DATE_FROM, row["date_to"]), flush=True)
        write_manifest(row, fp, accepted)
        if not todo:
            print("[realmoney] %s: обе руки уже посчитаны -> %s" % (row["symbol"], cat), flush=True)
            return res_all, fail_all
        for flags, group in arm_groups(todo, deposit):
            print("[realmoney] %s: руки %s одним заданием -> %s"
                  % (row["symbol"], ", ".join(group), cat), flush=True)
            res, fail = dispatch(
                STUDY, {a: row["arms"][a] for a in group}, row["symbol"], DATE_FROM, row["date_to"],
                list(flags), cat,
                mem_per_worker_mb=mem_per_worker_for(row["symbol"], DATE_FROM, row["date_to"]),
                remote_max_workers=remote_max_workers, local_per_worker_gb=3.0,
                job_timeout=10800, allow_local_fallback=False)
            res_all.update({"%s__%s" % (row["symbol"], k): v for k, v in (res or {}).items()})
            fail_all.update({"%s__%s" % (row["symbol"], k): v for k, v in (fail or {}).items()})
        return res_all, fail_all

    # Symbols in PARALLEL threads (06.09 22:00, operator: «недогруз - это нормально?»):
    # one arm per dispatch call and symbols in a row meant ONE farm worker whatever
    # --remote-max-workers said. The farm pool admits by memory, so the width here
    # is only how many symbols are in flight; each thread keeps its own namespace.
    import concurrent.futures as _cf
    res_all, fail_all = {}, {}
    with _cf.ThreadPoolExecutor(max_workers=max(1, int(parallel_symbols))) as ex:
        for res, fail in ex.map(_one, rows):
            res_all.update(res)
            fail_all.update(fail)
    return study_exit(STUDY, res_all, fail_all)


# --- the report ---------------------------------------------------------------

def _load_arm_cards(cat: str) -> dict:
    from edge_columns import card_cycles
    out = {}
    for p in cardfile.card_paths(cat):
        if os.path.basename(p) == "manifest.json":
            continue
        try:
            d = cardfile.read_json(p)
        except (OSError, ValueError):
            continue
        m = (d.get("payload") or {}).get("metrics") or {}
        if m:
            out[os.path.basename(p)[:-5]] = (d, m, card_cycles(d))
    return out


def judge_arm(card: dict, cfg: dict, symbol: str, card_ref: str = "", root: str = None) -> dict:
    """A dispatcher result card carries worker_flags (with --reference-deposit)
    and the window, but no config - inject the arm's own config and the judge
    reads it exactly as it reads a champion card (t214_reselect does the same).

    `root` is where the TAPE lives: has_monster globs <root>/tick_cache for the
    H1 series, and a worktree without ticks would refuse every card on a
    criterion about data, not about the card."""
    import champion_judge as cj
    d = dict(card)
    d["config"] = {k: v for k, v in (cfg or {}).items() if k != "symbol"}
    root = os.path.abspath(root or ROOT)
    if root == os.path.abspath(ROOT):
        return cj.judge_card(d, symbol, card_ref=card_ref)
    old = cj.ROOT
    cj.ROOT = root
    try:
        return cj.judge_card(d, symbol, card_ref=card_ref)
    finally:
        cj.ROOT = old


def _trades_of(m: dict):
    """The turnover column every run-result table owes (T-216): a wider spread
    buys fewer take-profits, and that shows up here before it shows up in the
    income."""
    v = m.get("trades")
    if v is None:
        v = m.get("total_trades")
    if v is None:
        v = m.get("cycles")
    return v


def summarize(rows: list) -> tuple:
    """(survived, judged) - the passport count the whole study exists for."""
    judged = [r for r in rows if r.get("judged")]
    return sum(1 for r in judged if r.get("passed")), len(judged)


def _manifest_of(sym: str, root: str) -> tuple:
    """(catalog, manifest dict) of a symbol's real-money study."""
    eff = champion_of(sym, root)
    cat = catalog_dir(sym, eff.get("run_id") or "")
    man = {}
    p = os.path.join(cat, "manifest.json")
    if os.path.exists(p):
        try:
            man = json.load(io.open(p, encoding="utf-8"))
        except (OSError, ValueError):
            man = {}
    return eff, cat, man


def verify(symbols: list, root: str = None) -> int:
    """The mini-run's JUDGE (standing rule: a mini-run that merely finishes is
    the failure the rule exists to catch). Three questions the cards must
    answer, and every one of them is a number only the CHANGED path produces:

      * did the pad fire - are the realmoney metrics different from control at
        all? Two identical cards mean spread_pad_pips never reached the engine
        (it is filtered by SupervisorConfig field names in the worker, so a
        misspelled field would be dropped in silence);
      * did the leverage travel - does the realmoney card carry
        --account-leverage 40 and the control one 500?
      * is the pad in the manifest positive, i.e. was it computed and not
        defaulted to zero somewhere on the way.
    """
    root = root or ROOT
    bad = 0
    seen = 0
    for sym in [s.upper() for s in symbols]:
        if sym in DEAD_BOOK:
            print("[verify] %-7s пропущен: %s" % (sym, DEAD_BOOK[sym]))
            continue
        _eff, cat, man = _manifest_of(sym, root)
        cards = _load_arm_cards(cat)
        if "control" not in cards or "realmoney" not in cards:
            print("[verify] %-7s ОТКАЗ: посчитано рук %d из 2 (%s)" % (sym, len(cards), cat))
            bad += 1
            continue
        seen += 1
        d_c, m_c, _ = cards["control"]
        d_r, m_r, _ = cards["realmoney"]
        pad = float(man.get("pad_pips") or 0.0)
        lev_c = _flag_value(d_c.get("worker_flags") or [], "--account-leverage")
        lev_r = _flag_value(d_r.get("worker_flags") or [], "--account-leverage")
        same = all(abs(float(m_c.get(k) or 0.0) - float(m_r.get(k) or 0.0)) < 1e-9
                   for k in ("net_profit_liquidation", "equity_max_drawdown"))
        why = []
        if pad <= 0.0:
            why.append("пад %.2f - руки одинаковы по построению" % pad)
        if same:
            why.append("метрики рук СОВПАЛИ (доход %.2f, пол %.2f) - пад до движка не дошёл"
                       % (float(m_r.get("net_profit_liquidation") or 0.0),
                          abs(float(m_r.get("equity_max_drawdown") or 0.0))))
        if lev_c != str(LAB_LEVERAGE) or lev_r != str(REAL_LEVERAGE):
            why.append("плечо в карточках %s / %s, ждали %d / %d"
                       % (lev_c, lev_r, LAB_LEVERAGE, REAL_LEVERAGE))
        if why:
            bad += 1
            print("[verify] %-7s ОТКАЗ: %s" % (sym, "; ".join(why)))
        else:
            print("[verify] %-7s ok: пад %.2f, плечо %s -> %s, доход %.0f -> %.0f, пол %.0f -> %.0f"
                  % (sym, pad, lev_c, lev_r,
                     float(m_c.get("net_profit_liquidation") or 0.0),
                     float(m_r.get("net_profit_liquidation") or 0.0),
                     abs(float(m_c.get("equity_max_drawdown") or 0.0)),
                     abs(float(m_r.get("equity_max_drawdown") or 0.0))))
    if bad:
        print("[verify] ОТКАЗ у %d символов - длинный прогон запускать НЕЛЬЗЯ" % bad)
        return 1
    print("[verify] ok: изменённый путь сработал у %d символов" % seen)
    return 0 if seen else 1


def _flag_value(flags: list, name: str):
    try:
        return str(flags[list(flags).index(name) + 1])
    except (ValueError, IndexError):
        return None


def report(symbols: list, deposit: int, root: str = None, out: str = None, stamp: bool = False) -> str:
    from champion_judge import stopped_out
    from edge_columns import edge_metrics
    from verdict_table import render
    root = root or ROOT
    symbols = [s.upper() for s in symbols]
    pads = []
    for sym in symbols:
        if PROFILE == "alfa" and sym in DEAD_BOOK:
            pads.append({"symbol": sym, "skip": DEAD_BOOK[sym]})
            continue
        _eff, _cat, man = _manifest_of(sym, root)
        pads.append({"symbol": sym, "tape": man.get("tape_pips"), "alfa": man.get("alfa_pips"),
                     "pad": man.get("pad_pips"), "samples": man.get("tape_samples") or 0,
                     "slice": man.get("tape_slice") or "-"}
                    if man else {"symbol": sym, "skip": "каталога нет - профиль ещё не считался"})
    L = [("ПРОФИЛЬ «РОБОФОРЕКС»: та же лента, плюс слиппедж 0.3 пипса, плечо 1:500 - все паспортные символы"
          if PROFILE == "robo" else
          "ПРОФИЛЬ «ЦЕНТ»: лента BrokerRа плюс книга ProCent (снимок 07.09) и слиппедж, плечо 1:500, контракт 100 000"
          if PROFILE == "cent" else
          "ПРОФИЛЬ «РЕАЛЬНЫЕ ДЕНЬГИ»: переживает ли паспорт чемпиона условия BrokerAа"),
         "окно %s..%s, депозит %d, плечо %d -> %d, спред по снимку %s, слиппедж %.1f пипса"
         % (DATE_FROM, DATE_TO, deposit, LAB_LEVERAGE, REAL_LEVERAGE, broker_pips()[2], SLIPPAGE_PIPS), ""]
    L += CENT_PREDICTION if PROFILE == "cent" else PREDICTION
    L += ["", pad_table_text(pads)]
    summary = []
    for sym in symbols:
        if PROFILE == "alfa" and sym in DEAD_BOOK:
            summary.append({"symbol": sym, "skip": DEAD_BOOK[sym]})
            continue
        eff, cat, man = _manifest_of(sym, root)
        cards = _load_arm_cards(cat)
        if "control" not in cards or "realmoney" not in cards:
            summary.append({"symbol": sym, "skip": "посчитано рук %d из 2 (%s)"
                                                   % (len(cards), os.path.basename(cat))})
            continue
        date_to = man.get("date_to") or DATE_TO
        table = [(name, m, cyc) for name, (d, m, cyc) in sorted(cards.items())]
        L.append(render(table, date_to, float(deposit),
                        title="=== %s: чемпион %s (%s), пад %s пипса, плечо %d"
                              % (sym, eff.get("run_id") or "-", eff.get("list") or "-",
                                 man.get("pad_pips", "?"), REAL_LEVERAGE)))
        d_c, m_c, cyc_c = cards["control"]
        d_r, m_r, cyc_r = cards["realmoney"]
        e_c = edge_metrics(m_c, cyc_c, date_to)
        e_r = edge_metrics(m_r, cyc_r, date_to)
        # A MISSING OR ZERO FLOOR IS "NOT MEASURED", NOT 1.0 (T-503): `or 1.0` turned
        # income/floor into raw income and a 900-dollar arm outscored a 5000/2000 control.
        fl_c = abs(float(m_c.get("equity_max_drawdown") or 0.0)) or None
        fl_r = abs(float(m_r.get("equity_max_drawdown") or 0.0)) or None
        cert = judge_arm(d_r, (man.get("arms") or {}).get("realmoney") or {}, sym,
                         card_ref=os.path.relpath(os.path.join(cat, "realmoney.json"), ROOT),
                         root=root)
        so = stopped_out((d_r.get("payload") or {}).get("stop_out"), m_r)
        tr_c, tr_r = _trades_of(m_c), _trades_of(m_r)
        summary.append({"symbol": sym, "judged": True, "passed": bool(cert["passed"]),
                        "ratio": e_r["liquidation"] / fl_r if fl_r else None,
                        "ratio_ctrl": e_c["liquidation"] / fl_c if fl_c else None,
                        "floor": fl_r, "floor_ctrl": fl_c,
                        "d_floor_pct": 100.0 * (fl_r - fl_c) / fl_c if (fl_c and fl_r) else None,
                        "trades": tr_r, "d_trades_pct": (100.0 * (tr_r - tr_c) / tr_c) if tr_c else None,
                        "stop_out": so, "pad": man.get("pad_pips"),
                        "hard_fail": cert.get("hard_fail") or [], "warn": cert.get("warn") or []})
        L.append("  судья паспорта на карточке realmoney: %s%s"
                 % ("ПАСПОРТ ВЫЖИЛ" if cert["passed"] else "ПАСПОРТА НЕТ: " + ", ".join(cert["hard_fail"]),
                    ("; предупреждения: " + ", ".join(cert["warn"])) if cert["warn"] else ""))
        L.append("")
        for extra in sorted(k for k in cards if k.startswith("realmoney_")):
            # the lever is judged against the arm it was added to, not the lab control
            d_x, m_x, cyc_x = cards[extra]
            L.append(render([("control", m_r, cyc_r), (extra[len("realmoney_"):], m_x, cyc_x)], date_to,
                            float(deposit),
                            title="--- %s: рычаг %s ПОВЕРХ руки realmoney (контроль здесь = realmoney)"
                                  % (sym, extra[len("realmoney_"):])))
            cert_x = judge_arm(d_x, (man.get("arms") or {}).get(extra) or {}, sym,
                               card_ref=os.path.relpath(os.path.join(cat, extra + ".json"), ROOT), root=root)
            L.append("  судья паспорта на карточке %s: %s" % (extra, "ПАСПОРТ ВЫЖИЛ" if cert_x["passed"]
                                                                 else "ПАСПОРТА НЕТ: " + ", ".join(cert_x["hard_fail"])))
            L.append("")
    L.append("СВОДКА ПО СИМВОЛАМ (рука realmoney против лабораторного контроля)")
    head = "%-8s %6s %10s %10s %9s %8s %8s %8s %8s  %s"
    L.append(head % ("символ", "пад", "доход/пол", "контроль", "пол", "d пол %",
                     "сделок", "d сдел%", "стоп-аут", "паспорт"))
    for r in summary:
        if r.get("skip"):
            L.append(head % (r["symbol"], "-", "-", "-", "-", "-", "-", "-", "-", r["skip"]))
            continue
        if r["ratio"] is None or r["ratio_ctrl"] is None:
            L.append(head % (r["symbol"], "%.2f" % (r["pad"] or 0.0),
                             "-" if r["ratio"] is None else "%.3f" % r["ratio"],
                             "-" if r["ratio_ctrl"] is None else "%.3f" % r["ratio_ctrl"],
                             "-" if r["floor"] is None else "%.0f" % r["floor"], "-",
                             r["trades"] if r["trades"] is not None else "-", "-",
                             "ДА" if r["stop_out"] else "нет",
                             "пол не измерен (%s) - доход/пол не считается; паспорт: %s"
                             % ("рука" if r["floor"] is None else "контроль",
                                "выжил" if r["passed"] else "НЕТ: " + ", ".join(r["hard_fail"]))))
            continue
        L.append("%-8s %6.2f %10.3f %10.3f %9.0f %+8.1f %8s %8s %8s  %s"
                 % (r["symbol"], r["pad"] or 0.0, r["ratio"], r["ratio_ctrl"], r["floor"],
                    r["d_floor_pct"] if r["d_floor_pct"] is not None else 0.0,
                    r["trades"] if r["trades"] is not None else "-",
                    ("%+.1f" % r["d_trades_pct"]) if r["d_trades_pct"] is not None else "-",
                    "ДА" if r["stop_out"] else "нет",
                    "выжил" if r["passed"] else "НЕТ: " + ", ".join(r["hard_fail"])))
    k, n = summarize(summary)
    L.append("")
    L.append("ИТОГ: паспорт выжил у %d из %d символов, досчитанных до обеих рук." % (k, n))
    L.append("ЧИТАТЬ ТАК: рука realmoney - это ЦЕНА (шире спред плюс слиппедж), она обязана")
    L.append("проигрывать контролю по доходу; вопрос исследования в другом - остаётся ли")
    L.append("карточка чемпионом по тому же судье, и не появляется ли стоп-аут при 1:40.")
    L.append("Колонка сделок - цена оборота: пад режет тейки раньше, чем доход.")
    L.append("Без арм: %s - у Альфы нет котировки (мёртвая книга, снимок 04.09)."
             % ", ".join(sorted(DEAD_BOOK)))
    if stamp:
        stamp_champions(summary, root)
    txt = "\n".join(L) + "\n"
    out = out or REPORT_TXT
    os.makedirs(os.path.dirname(out), exist_ok=True)
    io.open(out, "w", encoding="utf-8", newline="\n").write(txt)
    return txt


def stamp_champions(summary: list, root: str = None) -> int:
    """Write the real-money verdict into run_catalog/T215_CHAMPIONS/champions.json
    (and the tracked copy) so scripts/champions.py can say «паспорт лабораторный»
    next to GBPCHF and GBPUSD instead of leaving the reader to remember it.
    Returns the number of entries stamped."""
    from datetime import datetime
    root = root or ROOT
    lst_path = os.path.join(root, "run_catalog", "T215_CHAMPIONS", "champions.json")
    copy_path = os.path.join(root, "docs", "reports", "T215_passport_champions.json")
    if not os.path.exists(lst_path):
        return 0
    lst = json.load(io.open(lst_path, encoding="utf-8"))
    by_sym = {}
    for r in summary:
        if r.get("skip"):
            by_sym[r["symbol"]] = {"passport": None, "note": r["skip"]}
        else:
            by_sym[r["symbol"]] = {"passport": bool(r["passed"]),
                                   "ratio": None if r["ratio"] is None else round(r["ratio"], 4),
                                   "ratio_ctrl": None if r["ratio_ctrl"] is None else round(r["ratio_ctrl"], 4),
                                   "pad": r.get("pad"),
                                   "hard_fail": list(r.get("hard_fail") or [])}
    n = 0
    stamp_at = datetime.now().strftime("%Y-%m-%d %H:%M")
    for e in lst:
        v = by_sym.get((e.get("symbol") or "").upper())
        if v is None:
            continue
        e["realmoney"] = dict(v, stamped=stamp_at)
        n += 1
    io.open(lst_path, "w", encoding="utf-8").write(json.dumps(lst, ensure_ascii=False, indent=1))
    if os.path.isdir(os.path.dirname(copy_path)):
        io.open(copy_path, "w", encoding="utf-8").write(json.dumps(lst, ensure_ascii=False, indent=1))
    print("[realmoney] в список чемпионов записан вердикт real-money у %d символов" % n)
    return n


def _pid_alive(pid: int) -> bool:
    try:
        import psutil
        return psutil.pid_exists(pid)
    except Exception:                                    # noqa: BLE001
        try:
            os.kill(pid, 0)
            return True
        except OSError:
            return False


def take_study_lock(lock: str) -> bool:
    """mkdir lock with an owner pid inside. A lock whose owner is DEAD is stale and
    is taken over: 06.09 22:00 two relaunches of the robo profile printed the lock
    line and exited, because the lock dir of a killed run stayed behind - the farm
    idled for half an hour on a directory."""
    for _attempt in range(2):
        try:
            os.makedirs(lock)
            io.open(os.path.join(lock, "owner.pid"), "w").write(str(os.getpid()))
            return True
        except FileExistsError:
            owner = None
            try:
                owner = int(io.open(os.path.join(lock, "owner.pid")).read().strip())
            except (OSError, ValueError):
                owner = None
            if owner is not None and owner != os.getpid() and _pid_alive(owner):
                return False
            # no owner file (old lock) or a dead owner: stale, take it over
            import shutil
            shutil.rmtree(lock, ignore_errors=True)
    return False


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--symbols", default="", help="по умолчанию - все паспортные чемпионы")
    ap.add_argument("--deposit", type=int, default=DEPOSIT)
    ap.add_argument("--remote-max-workers", type=int, default=6)
    ap.add_argument("--parallel-symbols", type=int, default=4,
                    help="сколько символов подавать разом (руки символа - по очереди; ширину решает пул)")
    ap.add_argument("--root", default=ROOT,
                    help="дерево, ИЗ которого читаются ленты и каталоги (запись всегда в своё)")
    ap.add_argument("--mini", action="store_true", help="один символ (EURUSD), обе руки")
    ap.add_argument("--pads", action="store_true", help="только таблица падов")
    ap.add_argument("--dry", action="store_true", help="план без фермы")
    ap.add_argument("--verify", action="store_true",
                    help="судья мини-прогона: пад дошёл до движка, плечо доехало, руки различны")
    ap.add_argument("--report", action="store_true")
    ap.add_argument("--stamp", action="store_true", help="с --report: записать вердикт в T215_CHAMPIONS")
    ap.add_argument("--extra-arm", action="append", default=[], choices=sorted(EXTRA_ARM_FIELDS),
                    help="третья рука поверх realmoney (T-234 п.3): cbm2 - денежный тейк корзины 2 $")
    ap.add_argument("--profile", default="alfa", choices=("alfa", "robo", "cent"),
                    help="alfa: спред Альфы + слиппедж, плечо 1:40; robo: только слиппедж, плечо 1:500; "
                         "cent: книга ProCent (снимок 07.09) + слиппедж, плечо 1:500 (T-246)")
    ap.add_argument("--refresh-tape", action="store_true", help="пересчитать медиану ленты, минуя кэш")
    ap.add_argument("--no-prewarm", action="store_true",
                    help="не греть ленту фермы перед подачей (по умолчанию греем: диск 178 МБ/с против 4.0 ГБ/с из кэша)")
    ap.add_argument("--uncertified", action="store_true",
                    help="T-215: пустить чемпиона без паспорта; результат помечается как замер на номинальном")
    ap.add_argument("--accept-unfingerprinted", action="store_true",
                    help="T-503: принять карточки без отпечатка входов как посчитанные (иначе отказ)")
    ap.add_argument("--world", default="static", choices=sorted(WORLD_FLAGS),
                    help="T-476: мир денег рук - static (реестр) или fast (курс каждой сделки, T-465); "
                         "fast пишет в свои каталоги <префикс>FAST")
    a = ap.parse_args()
    set_profile(a.profile)
    set_world(a.world)
    global EXTRA_ARMS
    EXTRA_ARMS = tuple(a.extra_arm)
    if a.stamp and PROFILE != "alfa":
        ap.error("--stamp пишет вердикт real-money в список чемпионов - только профиль alfa")
    root = os.path.abspath(a.root)
    if a.symbols:
        symbols = [s.strip().upper() for s in a.symbols.split(",") if s.strip()]
    elif a.mini:
        symbols = ["EURUSD"]
    else:
        symbols = default_symbols(root)
        if not symbols:
            print("[realmoney] в T215_CHAMPIONS нет ни одного паспортного чемпиона (дерево %s)" % root)
            return 2
    if a.pads:
        print(pad_table_text(pad_table(symbols, root, a.refresh_tape)), end="")
        return 0
    if a.verify:
        return verify(symbols, root)
    if a.report:
        print(report(symbols, a.deposit, root, stamp=a.stamp), end="")
        print("[realmoney] отчёт: %s" % REPORT_TXT)
        return 0
    if a.dry:
        print(pad_table_text(pad_table(symbols, root, a.refresh_tape)), end="")
        print()
        for row in plan(symbols, root, a.deposit, a.uncertified, a.refresh_tape):
            if row.get("skip"):
                print("%-8s ПРОПУЩЕН: %s" % (row["symbol"], row["skip"]))
                continue
            print("%-8s чемпион %s (%s), пад %.2f, окно %s..%s, рук к счёту %d -> %s"
                  % (row["symbol"], row["run_id"], row["list"], row["pad"], DATE_FROM, row["date_to"],
                     sum(1 for st in arm_status(row["catalog"], row_fingerprints(row)).values()
                         if st != "done"),
                     os.path.relpath(row["catalog"], ROOT)))
        return 0
    # one lock per SYMBOL SET, not one for the whole driver: leverage is a worker
    # flag, so each symbol runs its two arms as two dispatches one after the
    # other - the only way to fill the farm is several instances on disjoint
    # symbols (06.09: a global lock made eight instances exit at once).
    lock = os.path.join(ROOT, "logs", "t215_realmoney_%s.lock" % ("-".join(sorted(symbols)) if symbols else "all"))
    os.makedirs(os.path.join(ROOT, "logs"), exist_ok=True)
    if not take_study_lock(lock):
        print("[realmoney] замок %s занят живым экземпляром - выхожу" % lock, flush=True)
        return 0
    try:
        return run(symbols, a.deposit, a.remote_max_workers, root, a.uncertified,
                   parallel_symbols=a.parallel_symbols, prewarm=not a.no_prewarm,
                   accept_unfingerprinted=a.accept_unfingerprinted)
    finally:
        import shutil
        shutil.rmtree(lock, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
