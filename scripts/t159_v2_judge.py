#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""T-159: paired judge of a v2-space campaign champion on the ROSTER's own
OOS windows - against the per-pair v1 champions AND against the family.

WHY A SECOND JUDGE. scripts/v2_champion_judge.py can only judge AUDUSD and
GBPUSD: it pairs against T-102 guard baselines, which exist for those two
symbols only. The rollout campaigns (tickets 20260825_0758*) are crosses,
and a cross has no T-102 base. The honest court for a cross already exists
and is paid for: T-033 step 2 ran, on ONE interleaved instrument, every
per-pair champion leg and every family leg over the roster's OOS windows
(run_catalog/T033_FAMILY_POOL/runs.json). This instrument adds exactly the
missing third column - the v2 champion's own legs on those SAME windows -
and judges the three side by side.

FAIRNESS BY CONSTRUCTION. The new legs go through the same dispatch path
with the same worker flags as the family legs (config_ab._worker_flags,
interleaved, deposit 10 000). Champion and family legs are REUSED from
step 2's state, never recomputed: same instrument, same recipe, so the
comparison judges configs and not code paths (T-136: the per-side and the
interleaved paths sit up to 0.32 eff apart).

IS CONTAMINATION IS MARKED, NOT HIDDEN. A v2 campaign's IS window is
2025-01..06, which overlaps two roster quarters. Those windows are marked
with `*` and every verdict is printed twice: over all windows and over the
clean-OOS subset only.

HOW IT IS JUDGED. Sign over windows and worst window, never the sum - the
excursion tail index of this family of series is about 1.35 (mean exists,
variance does not), so a sum is dominated by one quarter and proves
nothing.

    python -X utf8 scripts/t159_v2_judge.py --plan
    python -X utf8 scripts/t159_v2_judge.py --v2-judge run_catalog/V6_EURCAD_V2
    python -X utf8 scripts/t159_v2_judge.py --judge-only run_catalog/V6_EURCAD_V2
    python -X utf8 scripts/t159_v2_judge.py --l1-legality run_catalog/V6_EURCAD_V2_L1X10
    python -X utf8 scripts/t159_v2_judge.py --self-test
"""
from __future__ import annotations

import argparse
import json
import os
import statistics as st
import sys
import threading
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)
from python_bridge.catalog import cardfile  # noqa: E402  (T-231: cards may be .json.gz)
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

T033_STATE = os.path.join(ROOT, "run_catalog", "T033_FAMILY_POOL", "runs.json")
OUT_ROOT = os.path.join(ROOT, "run_catalog", "T159_V2_JUDGE")
DEPOSIT = 10000.0
JOB_TIMEOUT = 1800
HANG_EPS = -1.0          # a hang is a leftover basket worth less than -1 $

#: WRITTEN BEFORE THE FIRST RUN (standing rule: name the miss with a number).
#: 1. The v2 champion beats the per-pair v1 champions by paired median on at
#:    most half the judged symbols, and on strictly fewer of them once the two
#:    IS-overlapping windows are dropped.
#: 2. Worst window: the v2 champion's worst quarter is DEEPER than the v1
#:    champion's worst on the majority of judged symbols - the wider v2 bands
#:    (2-50 / 2-40, tier axes) are paid for in the tail, which is exactly what
#:    the "выигрыш куплен хвостом" note in T-159's why-block already suspects.
#: 3. Against the family the result is closer to a coin flip than against the
#:    champions: family >= v2 on roughly half the symbols.
#: 4. The two EURCAD band-extension variants do not both transfer: at most one
#:    of CORR4 / L1X10 beats plain V6_EURCAD_V2 by paired sign on the roster
#:    windows, despite both pressing their band edge in IS.
PREDICTION = [
    "1. v2 > v1-чемпионы по парной медиане не более чем на половине судимых "
    "символов; на чистом OOS - строго на меньшем их числе.",
    "2. worst у v2 ГЛУБЖЕ чемпионского на большинстве символов (хвост - цена "
    "широких полос v2).",
    "3. против семьи - ближе к монетке: семья >= v2 примерно на половине "
    "символов.",
    "4. из двух расширений EURCAD (CORR4, L1X10) не более одного бьёт "
    "V6_EURCAD_V2 знаком по окнам ростера.",
]


# ------------------------------------------------------------- champion ----

def floor_of(tr: dict):
    """|sum of per-side floating minima| - payload_row's own convention.

    Copied verbatim from scripts/v2_champion_judge.py so both judges pick a
    champion by the identical number."""
    hc = tr.get("hourly_curves") or {}
    worst = None
    for key in ("long", "short"):
        fm = [x for x in ((hc.get(key) or {}).get("floating_min") or [])
              if x is not None]
        if fm:
            worst = (worst or 0.0) + min(fm)
    return abs(worst) if worst is not None else None


class _Entry:
    __slots__ = ("name", "path")

    def __init__(self, path):
        self.path = path
        self.name = os.path.basename(path)


def _cards(catalog: str):
    for p in cardfile.card_paths(catalog):
        if not os.path.basename(p).startswith("_"):
            yield _Entry(p)


#: T-176 follow-up: an explicit champion, so a CANDIDATE OBJECTIVE can be
#: judged on the same windows as the campaign's own pick. Set by --champion;
#: empty means "use the campaign's own objective", i.e. the old behaviour.
CHAMPION_OVERRIDE = ""


def pick_champion(catalog: str) -> tuple:
    """(run_id, config, ipf, is_window) - max net_liq / |own floor|.

    The objective is the campaign's own (income_per_floor); pick_champion in
    v2_champion_judge.py is the same function, extended here to also return
    the campaign's IS period so contaminated roster windows can be marked."""
    best = None
    is_window = None
    want = CHAMPION_OVERRIDE
    for e in _cards(catalog):
        try:
            doc = cardfile.read_json(e.path)
        except (OSError, ValueError):
            continue
        tr = (doc.get("test_runs") or [{}])[0]
        m = tr.get("metrics") or tr
        liq = m.get("net_profit_liquidation")
        cfg = doc.get("config")
        if liq is None or not cfg:
            continue
        if is_window is None and tr.get("period"):
            is_window = tuple(tr["period"])
        floor = floor_of(tr)
        if not floor:
            continue
        ipf = float(liq) / floor
        rid = doc.get("run_id") or e.name
        if want:
            # explicit champion: take THIS card and stop comparing
            if rid.startswith(want) or want.startswith(rid):
                best = (rid, cfg, ipf)
            continue
        if best is None or ipf > best[2]:
            best = (rid, cfg, ipf)
    if best is None:
        raise SystemExit(f"ОТКАЗ: в {catalog} нет карточки с кривыми и деньгами")
    return best + (is_window,)


def catalog_symbol(catalog: str) -> str:
    """From the card's own `symbol` field - the source obliged to answer.

    Filenames start with the symbol too, but that is a convention; the field
    is the value the campaign actually wrote."""
    for e in _cards(catalog):
        try:
            doc = cardfile.read_json(e.path)
        except (OSError, ValueError):
            continue
        s = doc.get("symbol")
        if s:
            return s
        return e.name.split("_")[0]
    raise SystemExit(f"ОТКАЗ: в {catalog} нет карточек")


def l1_legality(catalog: str) -> int:
    """OnInit rule: take_proffit_level1 == 1 is refused by the real EA, so a
    campaign whose band admits 1 would be optimizing configs that cannot run.
    Counts cards over the WHOLE catalog, both sides."""
    n = bad = 0
    seen = {"buy": {}, "sell": {}}
    for e in _cards(catalog):
        try:
            cfg = cardfile.read_json(e.path).get("config") or {}
        except (OSError, ValueError):
            continue
        if not cfg:
            continue
        n += 1
        b = cfg.get("take_proffit_level1_base_buy")
        s = cfg.get("take_proffit_level1_base_sell")
        seen["buy"][b] = seen["buy"].get(b, 0) + 1
        seen["sell"][s] = seen["sell"].get(s, 0) + 1
        if b == 1 or s == 1:
            bad += 1
    print(f"законность {catalog}: карточек с конфигом {n}, "
          f"из них take_proffit_level1 == 1: {bad}")
    for side in ("buy", "sell"):
        vals = sorted((k for k in seen[side] if k is not None))
        print(f"  {side}: значения {vals}")
    print("ВЕРДИКТ: " + ("ЗАКОННА (запрещённого 1 нет)" if bad == 0
                         else f"НЕЗАКОННА, карточек с 1: {bad}"))
    return 0 if bad == 0 else 1


# --------------------------------------------------------------- roster ----

def roster(symbol: str) -> tuple:
    """(champ_by_campaign, family, family_lf) from step 2's state - reused,
    never recomputed."""
    rows = json.load(open(T033_STATE, encoding="utf-8"))
    return roster_from_rows(rows, symbol)


def roster_from_rows(rows, symbol: str) -> tuple:
    champ: dict = {}
    fam: dict = {}
    fam_lf: dict = {}
    for r in rows:
        if r.get("symbol") != symbol or r.get("error"):
            continue
        if r.get("net_profit_liquidation") is None:
            continue
        w = tuple(r["window"])
        kind = r.get("kind")
        if kind == "champ":
            # the campaign's WF class travels with the name: a FAIL opponent
            # is a weak bar and must not read as a strong one in the table
            name = f"{r['campaign']}[{r.get('cls') or '?'}]"
            champ.setdefault(name, {})[w] = r
        elif kind == "family":
            fam[w] = r
        elif kind == "family_lf":
            fam_lf[w] = r
    return champ, fam, fam_lf


def roster_windows(champ: dict, fam: dict) -> list:
    """Windows where at least one v1 champion leg exists - the court's own
    calendar. Family-only windows would leave the champion column empty."""
    wins = set()
    for legs in champ.values():
        wins |= set(legs)
    return sorted(wins)


def overlaps(w: tuple, is_win) -> bool:
    """True if roster window w shares any time with the campaign's IS."""
    if not is_win:
        return False
    return w[0] < is_win[1] and is_win[0] < w[1]


# ----------------------------------------------------------------- runs ----

#: T-194: namespace override for the judgment dir. Judging a NON-champion
#: rank into the catalog's own dir would ERASE the champion's legs (rows
#: are keyed by champion and filtered on load, see run_legs) - ranks live
#: in their own dirs, e.g. V9_X_CONS__r2. Set by --out-name.
OUT_NAME = ""


def out_paths(catalog: str) -> tuple:
    name = OUT_NAME or os.path.basename(catalog.rstrip("/\\"))
    d = os.path.join(OUT_ROOT, name)
    os.makedirs(d, exist_ok=True)
    return d, os.path.join(d, "runs.json")


def _persist(path, rows):
    json.dump(rows, open(path, "w", encoding="utf-8"),
              ensure_ascii=False, indent=1)


def run_legs(catalog: str, local_workers: int,
             use_remote: bool = False) -> None:
    import config_ab as cab
    from python_bridge.dispatch import LostJobsError, RemoteSpec, run_jobs
    symbol = catalog_symbol(catalog)
    rid, cfg, ipf, is_win = pick_champion(catalog)
    champ, fam, _lf = roster(symbol)
    wins = roster_windows(champ, fam)
    d, state = out_paths(catalog)
    json.dump({"champion": rid, "symbol": symbol, "catalog": catalog,
               "picked_by": "income_per_floor", "ipf_is": ipf,
               "is_window": list(is_win) if is_win else None},
              open(os.path.join(d, "champion.json"), "w", encoding="utf-8"),
              ensure_ascii=False, indent=1)
    print(f"чемпион {catalog}: {rid}, символ {symbol}, доход/пол IS "
          f"{ipf:.4f}, IS-окно {is_win}")
    rows = []
    done = set()
    if os.path.exists(state):
        rows = [r for r in json.load(open(state, encoding="utf-8"))
                if not r.get("error")]
        # T-177 CLASS, FOUND HERE 30.08: the key was symbol+window with no
        # champion in it, so judging a DIFFERENT champion of the same catalog
        # silently reused the previous one's legs - two different configs
        # produced a byte-identical verdict (0/10, median -525), which is what
        # gave it away. A leg is identified by WHOSE it is, not only by when.
        # Legacy rows carry no champion field; they are treated as belonging
        # to the champion recorded beside them and are dropped when it differs.
        rows = [r for r in rows if (r.get("champion") or rid) == rid]
        done = {r.get("key") for r in rows}
    todo = {}
    for w0, w1 in wins:
        key = f"V2__{symbol}__{rid[:8]}__{w0}__{w1}"
        if key in done:
            continue
        job = dict(cfg)
        job["__date_from__"], job["__date_to__"] = w0, w1
        todo[key] = (job, w0, w1)
    print(f"окон ростера {len(wins)}, к счёту {len(todo)}, "
          f"ЛОКАЛЬНО {local_workers} воркера (ферму не трогаем)")
    if not todo:
        return
    w_from = min(v[1] for v in todo.values())
    w_to = max(v[2] for v in todo.values())
    lock = threading.Lock()

    def on_result(key, payload):
        _job, a, b = todo[key]
        row = cab.payload_row("v2champ", a, b, payload, [], time.time())
        row.update({"kind": "v2champ", "symbol": symbol, "window": [a, b],
                    "key": key, "champion": rid, "catalog": catalog})
        with lock:
            rows[:] = [r for r in rows if r.get("key") != key] + [row]
            _persist(state, rows)
        print(f"  {a}: net_liq {row['net_profit_liquidation']:>10,.0f} "
              f"висяк {(row.get('hang') or 0):>9,.0f} "
              f"сделок {trades_of(row) if trades_of(row) is not None else 'NA'}",
              flush=True)

    scratch = os.path.join(ROOT, "scratch", f"t159_{symbol}")
    t0 = time.time()
    try:
        # remote=None by default: while rollout campaigns own the farm the
        # judge stays local. --remote (T-194) hands the legs to the farm
        # through the shared dispatcher - a 60-judgment rank sweep is hours
        # local and minutes at fleet; use it when the queue is empty.
        _res, failures = run_jobs(
            {k: v[0] for k, v in todo.items()}, symbol, w_from, w_to,
            worker_flags=cab._worker_flags(DEPOSIT, True),
            scratch=scratch, local_workers=local_workers,
            remote=RemoteSpec() if use_remote else None,
            job_timeout=JOB_TIMEOUT, on_result=on_result)
    except LostJobsError as e:
        print(f"  ПУЛ УМЕР: {e} - готовое сохранено", flush=True)
        failures = e.failures
    for key, err in failures.items():
        _job, a, b = todo[key]
        with lock:
            rows.append({"key": key, "kind": "v2champ", "symbol": symbol,
                         "window": [a, b], "error": str(err)[:200]})
            _persist(state, rows)
    print(f"[{symbol}] ноги закрыты за {(time.time() - t0) / 60:.1f} мин",
          flush=True)


# ---------------------------------------------------------------- judge ----

def trades_of(r: dict):
    """Trade count of one leg, or None if the payload never carried it.

    Standing rule (CLAUDE.md, 2026-08-25): every result table shows turnover
    next to the money, because two configs with equal income/floor are not
    equal if one buys it with three times the trades."""
    t = r.get("trades")
    return None if t is None else int(t)


def _med_trades(rows: list):
    vals = [t for t in (trades_of(r) for r in rows) if t is not None]
    return st.median(vals) if vals else None


def sign_block(mine: dict, other: dict, wins: list) -> dict:
    """Paired sign, worst and turnover over the given windows - never a sum."""
    common = [w for w in wins if w in mine and w in other]
    diffs = [mine[w]["net_profit_liquidation"]
             - other[w]["net_profit_liquidation"] for w in common]
    return {
        "n": len(common),
        "plus": sum(1 for x in diffs if x > 0),
        "med": st.median(diffs) if diffs else None,
        "worst_mine": min((mine[w]["net_profit_liquidation"]
                           for w in common), default=None),
        "worst_other": min((other[w]["net_profit_liquidation"]
                            for w in common), default=None),
        "hang_mine": sum(1 for w in common
                         if (mine[w].get("hang") or 0) < HANG_EPS),
        "hang_other": sum(1 for w in common
                          if (other[w].get("hang") or 0) < HANG_EPS),
        # DISCORDANT PAIRS, not the difference of the two totals above:
        # equal totals can hide "removed five, created five", and the two
        # readings call for opposite decisions (CLAUDE.md, 2026-08-26 -
        # the same correction the family judge got the same day).
        "hang_lost": sum(1 for w in common
                         if (other[w].get("hang") or 0) < HANG_EPS
                         and not (mine[w].get("hang") or 0) < HANG_EPS),
        "hang_gained": sum(1 for w in common
                           if (mine[w].get("hang") or 0) < HANG_EPS
                           and not (other[w].get("hang") or 0) < HANG_EPS),
        # MEDIAN per window, not a sum: the window count differs between
        # symbols, and the tail (alpha ~1.35) makes a sum unreadable here for
        # the same reason it does for money.
        "trades_mine": _med_trades([mine[w] for w in common]),
        "trades_other": _med_trades([other[w] for w in common]),
    }


def _cell_trades(v) -> str:
    return f"{v:>6,.0f}" if v is not None else "    NA"


def _fmt(b: dict) -> str:
    med = f"{b['med']:+10,.0f}" if b["med"] is not None else "        NA"
    return (f"{b['n']:>3}  {b['plus']:>2}/{b['n']:<3} {med}  "
            f"{b['worst_mine']:>10,.0f} против {b['worst_other']:>10,.0f}  "
            f"{b['hang_mine']:>2} против {b['hang_other']:<2} "
            f"{b.get('hang_lost', 0):>2}/{b.get('hang_gained', 0):<2} "
            f"{_cell_trades(b['trades_mine'])} против "
            f"{_cell_trades(b['trades_other'])}")


HEAD = ("оппонент                      n  окна+   парн.медиана        "
        "worst v2 против его     висяки ушёл/появ  сделок мед./окно")


def judge(catalog: str, quiet: bool = False) -> dict:
    d, state = out_paths(catalog)
    meta = json.load(open(os.path.join(d, "champion.json"), encoding="utf-8"))
    symbol = meta["symbol"]
    mine = {}
    for r in json.load(open(state, encoding="utf-8")):
        if r.get("error") or r.get("net_profit_liquidation") is None:
            continue
        mine[tuple(r["window"])] = r
    champ, fam, fam_lf = roster(symbol)
    wins = [w for w in roster_windows(champ, fam) if w in mine]
    is_win = tuple(meta["is_window"]) if meta.get("is_window") else None
    clean = [w for w in wins if not overlaps(w, is_win)]
    if not quiet:
        print(f"\n===== {symbol}: {os.path.basename(catalog)} =====")
        print(f"v2-чемпион {meta['champion']}, доход/пол IS "
              f"{meta['ipf_is']:.4f}, IS-окно "
              f"{is_win[0] if is_win else '?'}..{is_win[1] if is_win else '?'}")
        print(f"окон ростера с ногой v2: {len(wins)}, из них чистых OOS "
              f"{len(clean)} (пересекающие IS помечены *)")
        camp_names = sorted(champ)
        # every money column is followed by its own trade count (сд.)
        head = (f"{'окно':<12}{'*':<2}{'v2-чемпион':>12}{'сд.':>6}"
                f"{'семья':>12}{'сд.':>6}")
        for c in camp_names:
            head += f"{c[:19]:>20}{'сд.':>6}"
        print(head)

        def money_cell(r, w_money):
            if not r:
                return f"{'-':>{w_money}}{'-':>6}"
            return (f"{r['net_profit_liquidation']:>{w_money},.0f}"
                    + _cell_trades(trades_of(r)))

        for w in wins:
            star = "*" if overlaps(w, is_win) else " "
            line = f"{w[0]:<12}{star:<2}" + money_cell(mine[w], 12)
            line += money_cell(fam.get(w), 12)
            for c in camp_names:
                line += money_cell(champ[c].get(w), 20)
            print(line)
    out = {"symbol": symbol, "catalog": catalog, "blocks": {}}
    for label, wl in (("все окна", wins), ("чистый OOS", clean)):
        if not quiet:
            print(f"\n  {label} (n={len(wl)}):")
            print("  " + HEAD)
        blocks = {}
        for name, other in ([("СЕМЬЯ", fam), ("семья leak-free", fam_lf)]
                            + [(c, champ[c]) for c in sorted(champ)]):
            b = sign_block(mine, other, wl)
            if b["n"] == 0:
                continue
            blocks[name] = b
            if not quiet:
                print(f"  {name:<28}{_fmt(b)}")
        out["blocks"][label] = blocks
    if not quiet:
        print("  Знак по окнам и worst - вердикт; суммы не печатаются "
              "намеренно (хвост alpha ~1.35 делает сумму нечитаемой).")
        print("  Колонка 'сделок' в сводке - МЕДИАНА сделок за окно "
              "(не сумма), в таблице окон - сделки этого окна.")
        print("  Чемпионские и семейные ноги ПЕРЕИСПОЛЬЗОВАНЫ из "
              "T033_FAMILY_POOL (тот же прибор, тот же рецепт).")
    return out


def pairwise(cat_a: str, cat_b: str) -> int:
    """One extra row: two catalogs of the SAME symbol against each other -
    the EURCAD band-extension question (CORR4 / L1X10 against plain V2)."""
    _da, sa = out_paths(cat_a)
    _db, sb = out_paths(cat_b)
    ra = {tuple(r["window"]): r for r in json.load(open(sa, encoding="utf-8"))
          if not r.get("error") and r.get("net_profit_liquidation") is not None}
    rb = {tuple(r["window"]): r for r in json.load(open(sb, encoding="utf-8"))
          if not r.get("error") and r.get("net_profit_liquidation") is not None}
    wins = sorted(set(ra) & set(rb))
    b = sign_block(ra, rb, wins)
    print(f"{os.path.basename(cat_a):<24} против "
          f"{os.path.basename(cat_b):<20}{_fmt(b)}")
    return 0


# ------------------------------------------------------------- plan/main ----

def plan() -> int:
    rows = json.load(open(T033_STATE, encoding="utf-8"))
    roster_syms = sorted({r.get("symbol") for r in rows
                          if r.get("kind") == "champ" and not r.get("error")})
    print("ПРЕДСКАЗАНИЕ (записано ДО прогонов):")
    for line in PREDICTION:
        print("  " + line)
    print(f"\nсимволы ростера T-033: {', '.join(roster_syms)}")
    print("\nкаталог                       символ  карточек  окон ростера")
    cat_root = os.path.join(ROOT, "run_catalog")
    for name in sorted(os.listdir(cat_root)):
        if not name.startswith("V6_"):
            continue
        cat = os.path.join(cat_root, name)
        n = sum(1 for _ in _cards(cat))
        sym = catalog_symbol(cat)
        champ, fam, _lf = roster_from_rows(rows, sym)
        wins = roster_windows(champ, fam)
        mark = "" if wins else "  <- НЕТ окон ростера, судить нечем"
        print(f"{name:<30}{sym:<8}{n:>9}{len(wins):>14}{mark}")
    return 0


def self_test() -> int:
    tr = {"hourly_curves": {"long": {"floating_min": [-100.0, -50.0]},
                            "short": {"floating_min": [-200.0]}}}
    assert floor_of(tr) == 300.0
    assert floor_of({"hourly_curves": {}}) is None
    # IS overlap: a roster window touching the campaign's IS must be marked
    isw = ("2025-01-01", "2025-06-01")
    assert overlaps(("2024-12-01", "2025-03-01"), isw)
    assert overlaps(("2025-03-01", "2025-06-01"), isw)
    assert not overlaps(("2025-06-01", "2025-09-01"), isw)
    assert not overlaps(("2024-09-01", "2024-12-01"), isw)
    assert not overlaps(("2024-09-01", "2024-12-01"), None)
    # roster reuse: rows of another symbol and error rows are out of court
    rows = [
        {"kind": "champ", "campaign": "C1", "symbol": "S", "fold": "f0",
         "window": ["a", "b"], "net_profit_liquidation": 10.0, "hang": 0,
         "trades": 40},
        {"kind": "family", "symbol": "S", "window": ["a", "b"],
         "net_profit_liquidation": 4.0, "hang": -50.0, "trades": 20},
        {"kind": "champ", "campaign": "C1", "symbol": "OTHER",
         "window": ["a", "b"], "net_profit_liquidation": 99.0},
        {"kind": "champ", "campaign": "C1", "symbol": "S", "window": ["c", "d"],
         "error": "boom"},
    ]
    champ, fam, lf = roster_from_rows(rows, "S")
    assert list(champ) == ["C1[?]"] and len(champ["C1[?]"]) == 1 and not lf
    assert roster_windows(champ, fam) == [("a", "b")]
    champ["C1"] = champ.pop("C1[?]")
    # sign block: paired diff, worst and hangs, and NO sum anywhere
    mine = {("a", "b"): {"net_profit_liquidation": 7.0, "hang": 0,
                         "trades": 61},
            ("x", "y"): {"net_profit_liquidation": -5.0, "hang": -20.0,
                         "trades": 9}}
    b = sign_block(mine, fam, [("a", "b"), ("x", "y")])
    assert b["n"] == 1 and b["plus"] == 1 and b["med"] == 3.0
    assert b["worst_mine"] == 7.0 and b["worst_other"] == 4.0
    assert b["hang_mine"] == 0 and b["hang_other"] == 1
    # turnover column: MEDIAN over the common windows only - the ("x","y")
    # leg has no opponent, so its 9 trades must not enter the block
    assert b["trades_mine"] == 61 and b["trades_other"] == 20
    b2 = sign_block(mine, champ["C1"], [("a", "b")])
    assert b2["plus"] == 0 and b2["med"] == -3.0
    assert b2["trades_other"] == 40
    # a payload that never carried the count must read NA, never 0
    noc = {("a", "b"): {"net_profit_liquidation": 1.0}}
    bn = sign_block(noc, fam, [("a", "b")])
    assert bn["trades_mine"] is None and _cell_trades(None).strip() == "NA"
    assert trades_of({"trades": "12"}) == 12 and trades_of({}) is None
    assert "NA" in _fmt(bn) and "сделок" in HEAD
    # an empty intersection must not fake a verdict
    assert sign_block(mine, {}, [("a", "b")])["n"] == 0
    print("самопроверка t159_v2_judge: OK (пол суммой сторон, пометка "
          "IS-пересечения, переиспользование ростера, знак и worst без сумм, "
          "колонка сделок медианой и NA при отсутствии)")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--v2-judge", metavar="CATALOG",
                    help="прогнать ноги v2-чемпиона и судить")
    ap.add_argument("--judge-only", metavar="CATALOG")
    ap.add_argument("--l1-legality", metavar="CATALOG")
    ap.add_argument("--pairwise", nargs=2, metavar=("A", "B"))
    ap.add_argument("--plan", action="store_true")
    ap.add_argument("--local-workers", type=int, default=2)
    ap.add_argument("--champion", default="",
                    help="судить ИМЕННО этот run_id, а не победителя "
                         "действующей целевой функции (T-176: проверка "
                         "кандидата в целевую функцию на тех же окнах)")
    ap.add_argument("--out-name", default="",
                    help="имя каталога суда в T159_V2_JUDGE вместо базового "
                         "имени каталога (T-194: ранги 2-5 судятся в СВОИ "
                         "каталоги, иначе они стирают ноги чемпиона)")
    ap.add_argument("--remote", action="store_true",
                    help="ноги считает ферма через общий диспетчер (T-194); "
                         "по умолчанию локально, как раньше")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args()
    global CHAMPION_OVERRIDE, OUT_NAME
    CHAMPION_OVERRIDE = a.champion or ""
    OUT_NAME = a.out_name or ""
    if a.self_test:
        return self_test()
    if a.plan:
        return plan()
    if a.l1_legality:
        return l1_legality(a.l1_legality)
    if a.pairwise:
        return pairwise(a.pairwise[0], a.pairwise[1])
    if a.judge_only:
        judge(a.judge_only)
        return 0
    if a.v2_judge:
        run_legs(a.v2_judge, a.local_workers, use_remote=a.remote)
        judge(a.v2_judge)
        return 0
    ap.error("нужен --v2-judge, --judge-only, --plan, --l1-legality "
             "или --self-test")


if __name__ == "__main__":
    sys.exit(main())
