#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""T-155: a slippage model built from the live bot's OWN fills. Zero engine runs.

WHY. Every conclusion about tiny takes (T-120 tp02/tp08, cbm2 with x2.7
turnover) is an UPPER estimate: the engine fills at the intended price and
models no slippage at all. Meanwhile the live bot has been writing real
intent -> fill pairs into C:\\MT5Live\\bot_state\\wal.jsonl since 02.08 and
nobody has ever read them.

WHAT IT MEASURES. For every cid that has both an intent and a filled result,
the price difference in pips, SIGNED SO THAT ADVERSE IS POSITIVE:

    market_open  is_buy=true   ->  fill - intent   (paying more is bad)
    market_open  is_buy=false  ->  intent - fill   (getting less is bad)
    close of a BUY position    ->  intent - fill   (the deal is a sell)
    close of a SELL position   ->  fill - intent   (the deal is a buy)

The side of a close_position intent is NOT in the record - it carries a
ticket, not is_buy. It is resolved through the ticket: an MT5 market open's
position ticket is the `order` id of its own result. A close whose opening
order is not in the data is counted and named, never guessed - see the
standing rule about deriving a number instead of asking the source.

THE TRAP THE TASK NAMES. The wal is truncated when the bot is redeployed,
so every run copies the pairs it read into data/live_fills/fills.jsonl in
APPEND mode, deduplicated by cid. The live bot's wal is opened READ-ONLY
and is never written to, under any flag.

REFUSAL. Under --min-pairs (default 200) the instrument refuses to judge
and prints the current n plus the date the sample would suffice at the
observed pace. A median over 23 fills is not a slippage model.

    python -X utf8 scripts/t155_slippage.py
    python -X utf8 scripts/t155_slippage.py --wal <path> --no-append
    python -X utf8 scripts/t155_slippage.py --self-test
"""
from __future__ import annotations

import argparse
import datetime as _dt
import json
import math
import os
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

#: the live bot's write-ahead log. READ-ONLY here, always.
DEFAULT_WAL = r"<MT5_LIVE_HOME>\bot_state\wal.jsonl"

#: the accumulated copy - survives a redeploy that truncates the wal.
DEFAULT_OUT = os.path.join(ROOT, "data", "live_fills", "fills.jsonl")

#: the manifest of live bots - the sweep's roster (T-239, 06.09.2026).
DEFAULT_MANIFEST = r"<MT5_LIVE_HOME>\autostart.json"

#: PER-BROKER piggy bank (T-239). Two demos now run the SAME cards - Alfa
#: 1:40 with rfd symbols and BrokerR 1:500 - and the whole point of the
#: pair is "what does the broker cost". Pouring both into one fills.jsonl
#: would average exactly the difference the test exists to measure, so a
#: broker gets its own file AND every record carries `broker`/`bot`.
def broker_dir(broker: str) -> str:
    return os.path.join(ROOT, "data", "live_fills", broker, "fills.jsonl")


#: server name -> short broker key. An unknown server is slugified rather
#: than dropped: a nameless broker must still land somewhere visible.
BROKER_BY_SERVER = {"roboforex": "robo", "alfaforexru": "alfa",
                    "alfaforex": "alfa"}

#: below this many judged pairs the instrument refuses to judge.
MIN_PAIRS = 200

#: last-resort pip sizes if tick_cache is unavailable. Only for the fallback
#: path; the printout says which source was used for each symbol.
PIP_FALLBACK = {"EURUSD": 0.0001, "XAUUSD": 0.01}

#: T-120 numbers the correction below is meant to sit beside (FINDINGS 23.08):
#: threshold from own ticks AUDUSD 0.534 pips, GBPUSD 1.130 pips; at take 2
#: that is 27% and 57% of gross, at take 8 already 7% and 14%.
T120_THRESHOLDS = {"AUDUSD": 0.534, "GBPUSD": 1.130}


# ---------------------------------------------------------------- pip size

_PIP_CACHE: dict = {}


BROKER_SUFFIXES = ("rfd",)         # Alfa-Forex writes every symbol with the suffix rfd


def broker_root(symbol: str) -> str:
    """The symbol without the broker's own suffix: AUDCADrfd -> AUDCAD, XAUUSD -> XAUUSD (only a name that stays a name after cutting)."""
    for suf in BROKER_SUFFIXES:
        if symbol.endswith(suf) and len(symbol) - len(suf) >= 6:
            return symbol[:-len(suf)]
    return symbol


def pip_size(symbol: str) -> tuple:
    """(pip, source) for a symbol. tick_cache first, table second."""
    if symbol in _PIP_CACHE:
        return _PIP_CACHE[symbol]
    root = broker_root(symbol)
    if root != symbol:                 # AUDCADrfd is AUDCAD at Alfa: the suffix carries no pip (30.09: 616 Alfa pairs were "outside the court")
        _PIP_CACHE[symbol] = pip_size(root)
        return _PIP_CACHE[symbol]
    got = None
    try:
        if ROOT not in sys.path:
            sys.path.insert(0, ROOT)
        from python_bridge import tick_cache  # noqa: PLC0415
        got = (float(tick_cache.load_pip_size(symbol)), "tick_cache")
    except Exception:
        got = None
    if got is None:
        if symbol in PIP_FALLBACK:
            got = (PIP_FALLBACK[symbol], "таблица-запасная")
        else:
            got = (None, "НЕИЗВЕСТЕН")
    _PIP_CACHE[symbol] = got
    return got


# ------------------------------------------------------------------ reading


def read_jsonl(path: str) -> tuple:
    """(records, n_bad). Read-only; a truncated tail line is skipped, not fatal."""
    recs, bad = [], 0
    if not os.path.exists(path):
        return recs, bad
    with open(path, "r", encoding="utf-8", errors="replace") as fh:
        for line in fh:
            line = line.strip()
            if not line:
                continue
            try:
                recs.append(json.loads(line))
            except Exception:
                bad += 1
    return recs, bad


def pair_wal(records: list) -> tuple:
    """Pair intents with filled results by cid.

    Returns (pairs, diag). A pair is a dict with the RAW fields only - the
    signed slippage is derived later, so that an unresolved close can be
    resolved by a future run whose data contains the opening order.
    """
    intents, results = {}, {}
    diag = {"intents": 0, "results": 0, "not_filled": 0, "other": 0}
    for r in records:
        t = r.get("t")
        if t == "intent":
            diag["intents"] += 1
            intents[r.get("cid")] = r
        elif t == "result":
            diag["results"] += 1
            if r.get("status") == "filled":
                results[r.get("cid")] = r
            else:
                diag["not_filled"] += 1
        else:
            diag["other"] += 1
    pairs = []
    for cid, res in results.items():
        it = intents.get(cid)
        if it is None:
            continue
        if it.get("price") is None or res.get("price") is None:
            continue
        pairs.append({
            "cid": cid,
            "op": it.get("op"),
            "symbol": it.get("symbol"),
            "magic": it.get("magic"),
            "is_buy": it.get("is_buy"),      # market_open only
            "ticket": it.get("ticket"),      # close_position only
            "lot": res.get("lot", it.get("lot")),
            "intent_ts": it.get("ts"),
            "result_ts": res.get("ts"),
            "intent_price": it.get("price"),
            "fill_price": res.get("price"),
            "order": res.get("order"),
            "deal": res.get("deal"),
        })
    diag["unpaired_intents"] = len(intents) - sum(1 for c in intents if c in results)
    diag["unpaired_results"] = sum(1 for c in results if c not in intents)
    pairs.sort(key=lambda p: (p.get("intent_ts") or 0.0, str(p.get("cid"))))
    return pairs, diag


# --------------------------------------------------------------- resolution


def ticket_sides(pairs: list) -> dict:
    """order id -> is_buy, from every market_open in the sample.

    An MT5 market open's POSITION ticket is the `order` id of its own result;
    that is what a later close_position intent carries in `ticket`.
    """
    out = {}
    for p in pairs:
        if p.get("op") == "market_open" and p.get("order") is not None:
            if p.get("is_buy") is not None:
                out[p["order"]] = bool(p["is_buy"])
    return out


def adverse_pips(pair: dict, sides: dict) -> tuple:
    """(adverse pips, deal_is_buy, reason-if-unjudged).

    Positive = against us. None means the pair cannot be signed honestly.
    """
    op = pair.get("op")
    if op == "market_open":
        deal_is_buy = pair.get("is_buy")
        if deal_is_buy is None:
            return None, None, "market_open без is_buy"
    elif op == "close_position":
        pos = sides.get(pair.get("ticket"))
        if pos is None:
            return None, None, "закрытие: сторона позиции неизвестна"
        deal_is_buy = not pos            # closing a buy sells, and back
    else:
        return None, None, f"операция вне разбора: {op}"
    pip, _src = pip_size(pair.get("symbol") or "")
    if not pip:
        return None, deal_is_buy, f"нет размера пипса для {pair.get('symbol')}"
    d = float(pair["fill_price"]) - float(pair["intent_price"])
    if not deal_is_buy:
        d = -d
    v = round(d / pip, 3)
    return (0.0 if v == 0 else v), deal_is_buy, None   # kill negative zero


def group_of(pair: dict, deal_is_buy) -> str:
    if pair.get("op") == "close_position":
        return "close_position"
    return "market_open buy" if deal_is_buy else "market_open sell"


def hour_of(ts) -> int:
    if ts is None:
        return -1
    return _dt.datetime.fromtimestamp(float(ts), _dt.timezone.utc).hour


# ------------------------------------------------------------------ dataset


def load_dataset(path: str) -> tuple:
    recs, bad = read_jsonl(path)
    return recs, bad


#: A fill that lands more than this far from its own intent, RELATIVELY, is
#: not slippage - it is a broken intent price. Found 06.09.2026 while first
#: sweeping the old wals: the two BrokerR family bots of 27.08 wrote
#: intents at 1.4035 for EURCAD while the market quoted 1.61603 (a 15%
#: gap, 2 125 "pips"), and 250 such pairs per bot would have moved the
#: median of the whole robo piggy bank. Real FX slippage is tens of points:
#: 0.2% of price is 23 pips on EURCAD and 4 dollars on gold - two orders of
#: magnitude above anything ever measured here, so nothing real is refused.
SANE_REL_DEV = 0.002


def is_sane(pair: dict) -> bool:
    ip, fp = pair.get("intent_price"), pair.get("fill_price")
    if not ip or not fp:
        return False
    try:
        return abs(float(fp) / float(ip) - 1.0) <= SANE_REL_DEV
    except (TypeError, ValueError, ZeroDivisionError):
        return False


def split_sane(pairs: list) -> tuple:
    """(sane, insane). The insane ones are COUNTED AND NAMED by the caller,
    never dropped in silence - a wal that produces them is broken, and that
    is itself a finding."""
    sane = [p for p in pairs if is_sane(p)]
    insane = [p for p in pairs if not is_sane(p)]
    return sane, insane


def dedup_key(pair: dict) -> tuple:
    """(magic, cid) - the identity of a fill in the dataset.

    cid alone was enough while ONE bot wrote the wal; a cid is
    `<session prefix>-<counter>` and two bots that start in the same second
    share the prefix. Six shadow bots now write into two piggy banks
    (T-239), so the magic - which is unique per bot by construction - joins
    the key. Old records all carry a magic, so this is a refinement, not a
    migration."""
    return (pair.get("magic"), pair.get("cid"))


def append_dataset(path: str, pairs: list, known: set, stamp: dict = None) -> int:
    """Append pairs whose (magic, cid) is new. `stamp` adds provenance fields
    (broker, bot) to every appended record. Returns how many were written."""
    fresh = [p for p in pairs if dedup_key(p) not in known]
    if not fresh:
        return 0
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(path, "a", encoding="utf-8", newline="\n") as fh:
        for p in fresh:
            rec = {**p, **(stamp or {})}
            fh.write(json.dumps(rec, ensure_ascii=False, sort_keys=True) + "\n")
    return len(fresh)


def merge_by_cid(*groups) -> list:
    """First occurrence of a (magic, cid) wins; order is by intent ts."""
    seen, out = set(), []
    for g in groups:
        for p in g:
            key = dedup_key(p)
            if key in seen:
                continue
            seen.add(key)
            out.append(p)
    out.sort(key=lambda p: (p.get("intent_ts") or 0.0, str(p.get("cid"))))
    return out


# -------------------------------------------------------------- the roster


def broker_of(server: str) -> str:
    """Short broker key from an MT5 server name ('BrokerR-ECN' -> 'robo')."""
    head = (server or "").split("-")[0].strip().lower()
    if head in BROKER_BY_SERVER:
        return BROKER_BY_SERVER[head]
    slug = "".join(ch for ch in head if ch.isalnum())
    return slug or "unknown"


def roster(manifest_path: str, include_disabled: bool = True) -> list:
    """[{name, broker, symbol, magic, wal, config}] for every bot in the
    manifest. A DISABLED bot is included by default on purpose: its wal
    still holds real intent -> fill pairs, and those are data, not a
    running process."""
    out = []
    try:
        with open(manifest_path, encoding="utf-8-sig") as f:
            manifest = json.load(f)
    except (OSError, ValueError) as e:
        print(f"ОТКАЗ: манифест {manifest_path} не читается: {e}")
        return out
    for bot in manifest.get("bots") or []:
        if not include_disabled and not bot.get("enabled", True):
            continue
        cfg_path = bot.get("config") or ""
        try:
            with open(cfg_path, encoding="utf-8-sig") as f:
                cfg = json.load(f)
        except (OSError, ValueError):
            print(f"  {bot.get('name')}: конфиг {cfg_path} не читается - пропускаю")
            continue
        state_dir = cfg.get("state_dir") or ""
        out.append({
            "name": bot.get("name") or os.path.basename(cfg_path),
            "enabled": bool(bot.get("enabled", True)),
            "broker": broker_of(cfg.get("server", "")),
            "server": cfg.get("server", ""),
            "symbol": cfg.get("symbol", ""),
            "magic": cfg.get("magic"),
            "config": cfg_path,
            "wal": os.path.join(state_dir, "wal.jsonl") if state_dir else "",
        })
    return out


def orphan_wals(manifest_path: str, claimed: set) -> list:
    """Wals in the live dir that NO manifest bot claims - a bot that was
    renamed, retired or repointed at a new state_dir leaves its fills
    behind, and a silent loss of a hundred real fills is exactly what this
    collector exists to prevent. Named, never swept blind: the broker of an
    orphan cannot be asked of any source, so the operator passes it with
    --extra-wal <брокер>=<путь>."""
    root = os.path.dirname(manifest_path) or "."
    out = []
    try:
        names = sorted(os.listdir(root))
    except OSError:
        return out
    for name in names:
        wal = os.path.join(root, name, "wal.jsonl")
        if (name.startswith("bot_state") and os.path.exists(wal)
                and os.path.abspath(wal).lower() not in claimed
                and os.path.getsize(wal) > 0):
            out.append(wal)
    return out


def sweep(manifest_path: str, min_pairs: int, judge: bool = True,
          include_disabled: bool = True, extra: list = None,
          prune: bool = False) -> int:
    """Collect every bot's wal into its BROKER's piggy bank, then judge each
    broker's dataset separately. The wals are opened read-only, always."""
    bots = roster(manifest_path, include_disabled)
    for spec in (extra or []):
        broker, _sep, path = spec.partition("=")
        if not _sep:
            print(f"ОТКАЗ: --extra-wal ждёт <брокер>=<путь>, получено {spec!r}")
            return 2
        bots.append({"name": "EXTRA:" + os.path.basename(os.path.dirname(path)),
                     "enabled": False, "broker": broker, "server": "",
                     "symbol": "", "magic": None, "config": "", "wal": path})
    if not bots:
        print("ОТКАЗ: в манифесте нет ботов с читаемым конфигом")
        return 2
    print("=" * 72)
    print(f"T-155/T-239 сбор филлов по брокерам, манифест {manifest_path}")
    print("=" * 72)
    print(f"  {'бот':<18} {'брокер':<7} {'символ':<10} {'magic':>7} "
          f"{'строк':>7} {'пар':>6} {'новых':>6}")
    per_broker = {}
    claimed = set()
    refused = 0
    diag_all = {"intents": 0, "results": 0, "not_filled": 0,
                "unpaired_intents": 0, "unpaired_results": 0, "other": 0}
    for b in bots:
        if b["wal"]:
            claimed.add(os.path.abspath(b["wal"]).lower())
        if not b["wal"] or not os.path.exists(b["wal"]):
            print(f"  {b['name']:<18} {b['broker']:<7} {b['symbol']:<10} "
                  f"{str(b['magic']):>7} {'-':>7} {'-':>6} {'-':>6}  журнала нет")
            continue
        recs, _bad = read_jsonl(b["wal"])
        pairs, diag = pair_wal(recs)
        for k in diag_all:
            diag_all[k] += diag.get(k, 0)
        pairs, insane = split_sane(pairs)
        out = broker_dir(b["broker"])
        ds, _ds_bad = load_dataset(out)
        n = append_dataset(out, pairs, {dedup_key(p) for p in ds},
                           stamp={"broker": b["broker"], "bot": b["name"]})
        per_broker.setdefault(b["broker"], out)
        mark = ""
        if insane:
            w = max(insane, key=lambda p: abs(float(p["fill_price"]) / float(p["intent_price"]) - 1.0)
                    if p.get("intent_price") and p.get("fill_price") else 0.0)
            refused += len(insane)
            mark = (f"  ОТКАЗ {len(insane)} пар: цена замысла не с этого рынка "
                    f"(худшая {w.get('symbol')} замысел {w.get('intent_price')} -> "
                    f"филл {w.get('fill_price')})")
        print(f"  {b['name']:<18} {b['broker']:<7} {b['symbol']:<10} "
              f"{str(b['magic']):>7} {len(recs):>7} {len(pairs):>6} {n:>6}{mark}")
    print()
    orphans = orphan_wals(manifest_path, claimed)
    for wal in orphans:
        recs, _b = read_jsonl(wal)
        pairs, _d = pair_wal(recs)
        print(f"  ВНИМАНИЕ: {wal} - журнал ничей (в манифесте нет бота с этим "
              f"state_dir), {len(pairs)} пар лежат мимо копилки; собрать: "
              f"--extra-wal <брокер>={wal}")
    if orphans:
        print()
    if refused:
        print(f"  ВСЕГО ОТКАЗАНО {refused} пар с невменяемой ценой замысла "
              f"(порог {SANE_REL_DEV * 100:.1f}% от цены) - в копилку они не попали")
        print()
    worst = 0
    for broker in sorted(per_broker):
        out = per_broker[broker]
        ds, ds_bad = load_dataset(out)
        if prune:
            keep, drop = split_sane(ds)
            if drop:
                with open(out, "w", encoding="utf-8", newline="\n") as fh:
                    for p in keep:
                        fh.write(json.dumps(p, ensure_ascii=False, sort_keys=True) + "\n")
                print(f"  ПРОПОЛКА {broker}: выброшено {len(drop)} невменяемых пар "
                      f"из {len(ds)}")
                ds, ds_bad = load_dataset(out)
        else:
            _k, drop = split_sane(ds)
            if drop:
                print(f"  ВНИМАНИЕ: в копилке {broker} лежат {len(drop)} невменяемых "
                      f"пар - выполоть: --sweep --prune-insane")
        print(f"  копилка {broker}: {rel(out)} - пар {len(ds)}, битых {ds_bad}")
        if judge:
            print()
            print(f"### БРОКЕР {broker.upper()}")
            rc = report(merge_by_cid(ds), min_pairs, diag_all,
                        {"wal": f"(свод по манифесту, брокер {broker})",
                         "out": out, "wal_lines": 0, "wal_bad": 0,
                         "ds_pairs": len(ds), "ds_bad": ds_bad, "appended": 0})
            worst = max(worst, rc)
    return worst


def rel(path: str) -> str:
    try:
        rp = os.path.relpath(os.path.abspath(path), ROOT)
        return rp.replace("\\", "/") if not rp.startswith("..") else path
    except ValueError:
        return path


# ---------------------------------------------------------------- statistics


def quantile(vals: list, q: float):
    if not vals:
        return None
    s = sorted(vals)
    if len(s) == 1:
        return s[0]
    pos = q * (len(s) - 1)
    lo = int(math.floor(pos))
    hi = min(lo + 1, len(s) - 1)
    frac = pos - lo
    return s[lo] * (1.0 - frac) + s[hi] * frac


def describe(vals: list) -> dict:
    return {
        "n": len(vals),
        "median": quantile(vals, 0.5),
        "p90": quantile(vals, 0.9),
        "zero_share": (sum(1 for v in vals if abs(v) < 1e-9) / len(vals)) if vals else None,
        "mean": (sum(vals) / len(vals)) if vals else None,
    }


def _f(x, nd=3) -> str:
    if x is None:
        return "  n/a"
    if x == 0:
        x = 0.0            # "-0.000" is a float artefact, not a measurement
    return f"{x:.{nd}f}"


def print_table(title: str, rows: list) -> None:
    """rows: [(label, stats)] - ASCII only around the digits."""
    print(f"\n{title}")
    print(f"  {'группа':<20} {'n':>5} {'медиана':>9} {'p90':>9} "
          f"{'нулевых':>9} {'среднее':>9}")
    for label, st in rows:
        print(f"  {label:<20} {st['n']:>5} {_f(st['median']):>9} "
              f"{_f(st['p90']):>9} {_f(st['zero_share'], 2):>9} "
              f"{_f(st['mean']):>9}")


# -------------------------------------------------------------------- report


def sufficiency(pairs: list, need: int) -> str:
    """Honest arithmetic of when the sample would reach `need` at this pace."""
    ts = [p.get("intent_ts") for p in pairs if p.get("intent_ts")]
    n = len(pairs)
    if n < 2 or not ts:
        return "темп неизвестен: пар меньше двух"
    span_d = (max(ts) - min(ts)) / 86400.0
    if span_d <= 0.5:
        return f"темп неизвестен: окно данных {span_d:.2f} суток"
    rate = n / span_d
    first = _dt.datetime.fromtimestamp(min(ts), _dt.timezone.utc).date()
    last = _dt.datetime.fromtimestamp(max(ts), _dt.timezone.utc).date()
    missing = need - n
    if missing <= 0:
        return "выборка уже достаточна"
    days = missing / rate
    when = _dt.datetime.now(_dt.timezone.utc) + _dt.timedelta(days=days)
    return (f"окно {first} .. {last} = {span_d:.1f} суток, темп "
            f"{rate:.2f} пар/сутки; не хватает {missing} -> примерно "
            f"{days:.0f} суток, то есть около {when.date()}")


def cost_correction(by_symbol, min_pairs: int = MIN_PAIRS) -> None:
    """The T-120 correction the task asks to print beside the numbers.

    PER SYMBOL, NEVER POOLED (rv-drivers-2 F1, dw-05). The first version took ONE
    median over the whole book, and the book is mostly gold (1322 of 1368 judged
    pairs on 30.09): AUDUSD and GBPUSD were corrected with gold's slippage in
    gold's pips. Each T-120 symbol is now corrected with ITS OWN fills, only when
    it alone reaches `min_pairs`, and the share is printed from the median AND
    from the mean: with 70% exact fills the median is 0.0 while the mean cost
    is not. `by_symbol` maps a broker-root symbol to describe() of its fills;
    None means nothing was judged at all.
    """
    print("\nПОПРАВКА К ДОЛЕ ИЗДЕРЖЕК МЕЛКОГО ТЕЙКА (T-120)")
    print("  доля издержек = (порог + 2 x слиппедж символа) / тейк; слиппедж - "
          "по филлам ЭТОГО символа, медиана и среднее рядом")
    print("  порог по собственным тикам (FINDINGS 23.08): "
          f"AUDUSD {T120_THRESHOLDS['AUDUSD']:.3f} пипса, "
          f"GBPUSD {T120_THRESHOLDS['GBPUSD']:.3f}")
    print("  множитель 2 - слиппедж платится и на входе, и на выходе")
    if by_symbol is None:
        print("  СЛИППЕДЖ ЕЩЁ НЕ СУДИМ - подставлять нечего; числа T-120 "
              "(тейк 2: 27% и 57%; тейк 8: 7% и 14%) остаются "
              "БЕЗ слиппеджа, то есть НИЖНЕЙ границей издержек")
        return
    for sym, thr in sorted(T120_THRESHOLDS.items()):
        st = by_symbol.get(sym) or {"n": 0}
        was = [f"тейк {tp:.0f}: {thr / tp * 100:.0f}%" for tp in (2.0, 8.0)]
        if st["n"] < min_pairs:
            print(f"  {sym}: пар {st['n']} < {min_pairs} - не судим; было {', '.join(was)} "
                  "остаётся БЕЗ слиппеджа (нижняя граница)")
            continue
        got = []
        for word, key in (("по медиане", "median"), ("по среднему", "mean")):
            parts = [f"тейк {tp:.0f}: {(thr + 2.0 * st[key]) / tp * 100:.0f}%" for tp in (2.0, 8.0)]
            got.append(f"{word} {_f(st[key])} -> {', '.join(parts)}")
        print(f"  {sym} (n {st['n']}): было {', '.join(was)}; стало {'; '.join(got)}")
    print("  ОГОВОРКА: слиппедж каждого символа измерен на его собственных филлах "
          "живых ботов, порог - на собственных тиках BrokerR; перенос между "
          "брокерами НЕ проверен")


def report(pairs: list, min_pairs: int, wal_diag: dict, sources: dict) -> int:
    print("=" * 72)
    print("T-155: слиппедж живого бота, intent -> fill. Прогонов движка ноль.")
    print("=" * 72)
    print(f"  wal:      {sources['wal']}")
    print(f"  датасет:  {sources['out']}")
    print(f"  прочитано из wal: строк {sources['wal_lines']}, "
          f"битых {sources['wal_bad']}; из датасета пар "
          f"{sources['ds_pairs']}, битых {sources['ds_bad']}")
    print(f"  intent {wal_diag['intents']}, result {wal_diag['results']} "
          f"(не filled {wal_diag['not_filled']}), "
          f"intent без result {wal_diag['unpaired_intents']}, "
          f"result без intent {wal_diag['unpaired_results']}")
    print(f"  дописано в датасет новых пар: {sources['appended']}")
    print(f"  всего пар после слияния по cid: {len(pairs)}")

    sides = ticket_sides(pairs)
    judged, skipped = [], {}
    for p in pairs:
        val, deal_is_buy, why = adverse_pips(p, sides)
        if val is None:
            skipped[why] = skipped.get(why, 0) + 1
            continue
        judged.append((p, val, deal_is_buy))

    syms = sorted({p.get("symbol") for p in pairs if p.get("symbol")})
    print(f"  символы: {', '.join(syms) or 'нет'}; размер пипса: "
          + ", ".join(f"{s}={pip_size(s)[0]} ({pip_size(s)[1]})" for s in syms))
    print(f"  судимых пар {len(judged)}, вне суда {sum(skipped.values())}")
    for why, k in sorted(skipped.items()):
        print(f"    - {why}: {k}")
    print("  знак: ПОЛОЖИТЕЛЬНЫЙ = против нас (купили дороже / продали "
          "дешевле замысла)")

    if not judged:
        print("\nОТКАЗ СУДИТЬ: ни одной пары со знаком.")
        cost_correction(None, min_pairs)
        return 2

    vals_all = [v for _p, v, _b in judged]
    rows = [("ВСЕ", describe(vals_all))]
    for label in ("market_open buy", "market_open sell", "close_position"):
        sub = [v for p, v, b in judged if group_of(p, b) == label]
        if sub:
            rows.append((label, describe(sub)))
    sub = [v for p, v, _b in judged if p.get("op") == "market_open"]
    if sub:
        rows.append(("market_open обе", describe(sub)))
    print_table("СЛИППЕДЖ ПО ОПЕРАЦИЯМ, пипсы (+ = против нас)", rows)

    by_hour = {}
    for p, v, _b in judged:
        by_hour.setdefault(hour_of(p.get("result_ts")), []).append(v)
    hrows = [(f"час {h:02d} UTC" if h >= 0 else "час неизвестен",
              describe(by_hour[h])) for h in sorted(by_hour)]
    print_table("СЛИППЕДЖ ПО ЧАСАМ СУТОК (UTC по времени филла)", hrows)
    print("  ОГОВОРКА: час UTC, не серверный час брокера - смещение "
          "сессий сюда не заведено")

    # PER SYMBOL (30.09): the pooled table hid that the whole tail is gold - FX pairs sit at a mean of 0.02-0.12 pip, XAUUSD has p90 42 and
    # p99 153 units of ITS pip (0.01). One symbol's tail must not read as the book's slippage.
    by_sym = {}
    for p, v, _b in judged:
        by_sym.setdefault(broker_root(p.get("symbol") or "?"), []).append(v)
    srows = [(s_, describe(by_sym[s_])) for s_ in sorted(by_sym, key=lambda k: -len(by_sym[k]))]  # rank:ok - orders a table for the reader, selects nothing
    print_table("СЛИППЕДЖ ПО СИМВОЛАМ, пипсы каждого символа (+ = против нас)", srows)
    print("  ГРАНИЦА КОРПУСА: счета живых ботов - демо (T-488.1), лот 0.01-0.02; на реальном счёте и при большем лоте исполнение может быть другим")

    st = describe(vals_all)
    sym_st = {s_: describe(v_) for s_, v_ in by_sym.items()}
    print("\nИТОГ")
    print(f"  n {st['n']}, медиана {_f(st['median'])} пипса, "
          f"среднее {_f(st['mean'])}, "
          f"p90 {_f(st['p90'])}, доля нулевых {_f(st['zero_share'], 2)}"
          f" - СВОД по {len(by_sym)} символам, только справка: пипсы символов несоизмеримы")

    # THE GATE IS PER SYMBOL (dw-05): a pooled n of 1368 says nothing about a
    # symbol that owns 46 of them
    ripe = sorted(s_ for s_, v_ in sym_st.items() if v_["n"] >= min_pairs)
    if not ripe:
        big = max(by_sym, key=lambda k: len(by_sym[k]))  # rank:ok - names the closest symbol for the pace line, selects nothing
        print(f"\nОТКАЗ СУДИТЬ: ни один символ не набрал {min_pairs} пар "
              f"(больше всех {big}: {len(by_sym[big])}). "
              "Числа выше напечатаны как состояние сбора, а НЕ как модель "
              "слиппеджа - на такой выборке медиана по часу суток стоит на "
              "одной-двух сделках.")
        print(f"  {big}: " + sufficiency([p for p, _v, _b in judged
                                           if broker_root(p.get("symbol") or "?") == big], min_pairs))
        print("  ОГОВОРКА к темпу: wal обрезается при редеплое бота, так что "
              "наблюдаемый темп - оценка СНИЗУ по сохранившемуся окну; "
              "накопление в датасет как раз и лечит эту потерю")
        cost_correction(None, min_pairs)
        return 2

    print(f"  судимы по своей выборке (n >= {min_pairs}): {', '.join(ripe)}")
    cost_correction(sym_st, min_pairs)
    return 0


# ----------------------------------------------------------------- self-test


_SYN_WAL = [
    # buy open, filled 0.2 pips higher -> +0.2 against us
    {"t": "intent", "cid": "s-1", "ts": 1785704400.0, "op": "market_open",
     "symbol": "EURUSD", "is_buy": True, "lot": 0.01, "price": 1.10000},
    {"t": "result", "cid": "s-1", "ts": 1785704400.3, "status": "filled",
     "order": 1, "deal": 101, "price": 1.10002, "lot": 0.01},
    # sell open, filled 0.2 pips higher -> -0.2, in OUR favour
    {"t": "intent", "cid": "s-2", "ts": 1785708000.0, "op": "market_open",
     "symbol": "EURUSD", "is_buy": False, "lot": 0.01, "price": 1.10000},
    {"t": "result", "cid": "s-2", "ts": 1785708000.3, "status": "filled",
     "order": 2, "deal": 102, "price": 1.10002, "lot": 0.01},
    # close of the BUY position (ticket 1): the deal is a sell -> +0.3
    {"t": "intent", "cid": "s-3", "ts": 1785711600.0, "op": "close_position",
     "symbol": "EURUSD", "ticket": 1, "lot": 0.01, "price": 1.10000},
    {"t": "result", "cid": "s-3", "ts": 1785711600.3, "status": "filled",
     "order": 3, "deal": 103, "price": 1.09997, "lot": 0.01},
    # close of the SELL position (ticket 2): the deal is a buy -> +0.3
    {"t": "intent", "cid": "s-4", "ts": 1785715200.0, "op": "close_position",
     "symbol": "EURUSD", "ticket": 2, "lot": 0.01, "price": 1.10000},
    {"t": "result", "cid": "s-4", "ts": 1785715200.3, "status": "filled",
     "order": 4, "deal": 104, "price": 1.10003, "lot": 0.01},
    # exact fill -> zero
    {"t": "intent", "cid": "s-5", "ts": 1785718800.0, "op": "market_open",
     "symbol": "EURUSD", "is_buy": True, "lot": 0.01, "price": 1.10000},
    {"t": "result", "cid": "s-5", "ts": 1785718800.3, "status": "filled",
     "order": 5, "deal": 105, "price": 1.10000, "lot": 0.01},
    # intent with no result at all -> not a pair
    {"t": "intent", "cid": "s-6", "ts": 1785722400.0, "op": "market_open",
     "symbol": "EURUSD", "is_buy": True, "lot": 0.01, "price": 1.10000},
    # rejected result -> not a pair
    {"t": "intent", "cid": "s-7", "ts": 1785726000.0, "op": "market_open",
     "symbol": "EURUSD", "is_buy": False, "lot": 0.01, "price": 1.10000},
    {"t": "result", "cid": "s-7", "ts": 1785726000.3, "status": "rejected",
     "retcode": 10004, "price": 1.10000, "lot": 0.01},
    # close of a position opened before the log window -> counted, not guessed
    {"t": "intent", "cid": "s-8", "ts": 1785729600.0, "op": "close_position",
     "symbol": "EURUSD", "ticket": 999, "lot": 0.01, "price": 1.10000},
    {"t": "result", "cid": "s-8", "ts": 1785729600.3, "status": "filled",
     "order": 8, "deal": 108, "price": 1.10005, "lot": 0.01},
]


def self_test() -> int:
    assert broker_root("AUDCADrfd") == "AUDCAD" and broker_root("XAUUSD") == "XAUUSD" and broker_root("USDJPYrfd") == "USDJPY"
    assert broker_root("rfd") == "rfd" and broker_root("EURrfd") == "EURrfd"          # nothing left to be a symbol: not cut
    assert pip_size("AUDCADrfd") == pip_size("AUDCAD") and pip_size("USDJPYrfd") == pip_size("USDJPY")
    assert pip_size("AUDCADrfd")[0] == 0.0001 and pip_size("USDJPYrfd")[0] == 0.01, (pip_size("AUDCADrfd"), pip_size("USDJPYrfd"))
    tmp = tempfile.mkdtemp(prefix="t155_")
    wal = os.path.join(tmp, "wal.jsonl")
    out = os.path.join(tmp, "live_fills", "fills.jsonl")
    with open(wal, "w", encoding="utf-8", newline="\n") as fh:
        for r in _SYN_WAL:
            fh.write(json.dumps(r) + "\n")
        fh.write('{"t":"intent","cid":"s-9",\n')      # truncated tail line

    recs, bad = read_jsonl(wal)
    assert bad == 1, f"битая хвостовая строка не поймана: {bad}"
    pairs, diag = pair_wal(recs)
    assert len(pairs) == 6, f"пар должно быть 6, получено {len(pairs)}"
    assert diag["not_filled"] == 1, diag
    assert diag["unpaired_intents"] == 2, diag   # s-6 and s-7

    sides = ticket_sides(pairs)
    assert sides == {1: True, 2: False, 5: True}, sides

    vals, unresolved = {}, 0
    for p in pairs:
        v, _b, why = adverse_pips(p, sides)
        if v is None:
            unresolved += 1
            assert "сторона позиции неизвестна" in why, why
            continue
        vals[p["cid"]] = v
    assert unresolved == 1, unresolved
    want = {"s-1": 0.2, "s-2": -0.2, "s-3": 0.3, "s-4": 0.3, "s-5": 0.0}
    for cid, w in want.items():
        assert abs(vals[cid] - w) < 1e-9, f"{cid}: ждали {w}, вышло {vals[cid]}"

    st = describe(list(vals.values()))
    assert st["n"] == 5 and abs(st["median"] - 0.2) < 1e-9, st
    assert abs(st["p90"] - 0.3) < 1e-9, st
    assert abs(st["zero_share"] - 0.2) < 1e-9, st

    # both sides of the sign convention, stated as one assertion each
    assert vals["s-1"] > 0 and vals["s-2"] < 0, "знак на открытии перепутан"
    assert vals["s-3"] > 0 and vals["s-4"] > 0, "знак на закрытии перепутан"

    # append + dedup by (magic, cid): running twice must not double the dataset
    n1 = append_dataset(out, pairs, set(), stamp={"broker": "robo", "bot": "SELFTEST"})
    ds, _ = load_dataset(out)
    n2 = append_dataset(out, pairs, {dedup_key(p) for p in ds})
    ds2, _ = load_dataset(out)
    assert n1 == 6 and n2 == 0, (n1, n2)
    assert len(ds2) == 6, len(ds2)
    assert len(merge_by_cid(ds2, pairs)) == 6, "слияние по cid не дедуплицирует"
    assert all(r.get("broker") == "robo" and r.get("bot") == "SELFTEST" for r in ds2), \
        "клеймо брокера не проставлено"

    # T-239: the same cid from a DIFFERENT bot is a different fill, not a dup
    twin = [{**p, "magic": 779999} for p in pairs]
    n3 = append_dataset(out, twin, {dedup_key(p) for p in ds2},
                        stamp={"broker": "alfa", "bot": "SELFTEST2"})
    assert n3 == 6, f"тот же cid у другого бота обязан дописаться, вышло {n3}"
    ds3, _ = load_dataset(out)
    assert len(ds3) == 12, len(ds3)
    assert len(merge_by_cid(ds3)) == 12, "ключ дедупа не различает ботов"

    # the sanity gate: the 27.08 shape (EURCAD intent 1.4035 -> fill 1.61603)
    # must be refused, and a real 3-pip slip on the same pair must not be
    broken = {"cid": "x-1", "magic": 771010, "symbol": "EURCAD",
              "intent_price": 1.4035, "fill_price": 1.61603}
    real = {"cid": "x-2", "magic": 771010, "symbol": "EURCAD",
            "intent_price": 1.61600, "fill_price": 1.61630}
    assert not is_sane(broken), "невменяемая пара 1.4035 -> 1.61603 прошла гейт"
    assert is_sane(real), "настоящие 3 пипса слиппеджа отвергнуты гейтом"
    keep, drop = split_sane([broken, real])
    assert len(keep) == 1 and len(drop) == 1 and keep[0]["cid"] == "x-2", (keep, drop)

    # broker keys: the two servers in flight, plus an unknown one
    assert broker_of("BrokerR-ECN") == "robo", broker_of("BrokerR-ECN")
    assert broker_of("AlfaForexRU-Real") == "alfa", broker_of("AlfaForexRU-Real")
    assert broker_of("Some Broker-Demo") == "somebroker", broker_of("Some Broker-Demo")
    assert broker_of("") == "unknown"
    assert broker_dir("alfa").endswith(os.path.join("live_fills", "alfa", "fills.jsonl"))

    # the wal itself must be untouched by everything above
    recs2, _ = read_jsonl(wal)
    assert len(recs2) == len(recs), "wal изменился - это запрещено"

    # the sufficiency arithmetic is load-bearing in a refusal, so check it:
    # 20 pairs over exactly 10 days = 2.00 pairs/day, 180 missing -> 90 days
    t0 = 1785704400.0
    synth = [{"intent_ts": t0 + i * (10 * 86400.0 / 19.0)} for i in range(20)]
    msg = sufficiency(synth, 200)
    assert "темп 2.00 пар/сутки" in msg, msg
    assert "не хватает 180" in msg and "90 суток" in msg, msg
    assert "уже достаточна" in sufficiency(synth, 5)

    # under-sample must REFUSE, and the refusal must carry an exit code
    rc = report(merge_by_cid(ds2), MIN_PAIRS, diag,
                {"wal": wal, "out": out, "wal_lines": len(recs),
                 "wal_bad": bad, "ds_pairs": len(ds2), "ds_bad": 0,
                 "appended": n1})
    assert rc == 2, f"недобор обязан быть отказом, вернулось {rc}"

    print("\nсамопроверка t155_slippage: OK (пары 6, знаки обеих сторон "
          "0.2 / -0.2 / 0.3 / 0.3, медиана 0.2, p90 0.3, нулевых 0.20; "
          "закрытие без известной стороны вне суда; дозапись 6 + 0; "
          "тот же cid у другого magic дописан (6 -> 12); клеймо broker/bot "
          "на месте; BrokerR-ECN -> robo, AlfaForexRU-Real -> alfa; "
          "невменяемый замысел 1.4035 -> 1.61603 отвергнут, 3 пипса приняты; "
          "недобор 5 < 200 = отказ)")
    return 0


# ------------------------------------------------------------------- driver


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--wal", default=DEFAULT_WAL,
                    help="журнал живого бота, ТОЛЬКО чтение")
    ap.add_argument("--out", default=DEFAULT_OUT,
                    help="накопительный датасет, дозапись с дедупом по cid")
    ap.add_argument("--min-pairs", type=int, default=MIN_PAIRS)
    ap.add_argument("--no-append", action="store_true",
                    help="не дописывать датасет (только посчитать)")
    ap.add_argument("--broker", default="",
                    help="клеймо брокера; при нём --out по умолчанию "
                         "data/live_fills/<брокер>/fills.jsonl")
    ap.add_argument("--sweep", action="store_true",
                    help="обойти ВСЕХ ботов манифеста и разложить филлы по брокерам")
    ap.add_argument("--manifest", default=DEFAULT_MANIFEST)
    ap.add_argument("--quiet", action="store_true",
                    help="со --sweep: только состояние сбора, без таблиц")
    ap.add_argument("--extra-wal", action="append", default=[],
                    help="со --sweep: ничей журнал как <брокер>=<путь>")
    ap.add_argument("--prune-insane", action="store_true",
                    help="со --sweep: выполоть из копилок пары с невменяемой "
                         "ценой замысла (порог 0.2%% от цены)")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args()
    if a.self_test:
        return self_test()
    if a.sweep:
        return sweep(a.manifest, a.min_pairs, judge=not a.quiet,
                     extra=a.extra_wal, prune=a.prune_insane)
    if a.broker and a.out == DEFAULT_OUT:
        a.out = broker_dir(a.broker)

    if not os.path.exists(a.wal):
        print(f"ОТКАЗ СУДИТЬ: журнала нет: {a.wal}")
        return 2
    recs, wal_bad = read_jsonl(a.wal)
    wal_pairs, diag = pair_wal(recs)
    ds, ds_bad = load_dataset(a.out)

    appended = 0
    if not a.no_append:
        wal_pairs, insane = split_sane(wal_pairs)
        if insane:
            print(f"ОТКАЗ {len(insane)} пар: цена замысла дальше "
                  f"{SANE_REL_DEV * 100:.1f}% от филла - это не слиппедж, "
                  f"а сломанный замысел; в датасет они не пойдут")
        appended = append_dataset(a.out, wal_pairs, {dedup_key(p) for p in ds},
                                  stamp={"broker": a.broker} if a.broker else None)
        ds, ds_bad = load_dataset(a.out)

    pairs = merge_by_cid(ds, wal_pairs)
    return report(pairs, a.min_pairs, diag,
                  {"wal": a.wal, "out": a.out, "wal_lines": len(recs),
                   "wal_bad": wal_bad, "ds_pairs": len(ds), "ds_bad": ds_bad,
                   "appended": appended})


if __name__ == "__main__":
    sys.exit(main())
