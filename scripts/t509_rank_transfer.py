# -*- coding: utf-8 -*-
"""T-509: DOES THE RANKING OF CONFIGS TRANSFER BETWEEN ERAS? - THE PRE-CHECK BEFORE ANY SEARCH FOR NEW CHAMPIONS.

WHY. Operator 01.10: with the history longer (Dukascopy 2008-2022, T-508) is it worth searching for new champions? The incumbents (T215, picked on 2022-2026 alone) give 3-10 times
less yearly income/floor on the other eras. But CLAUDE.md measured that "the best on one window" does not carry to another one (T-274), and a search whose ranking the pre-check forbids
is not usable at all - neither its top nor its average. So the order of business is the pre-check: the ranking the campaign ACTUALLY performs (passport gate, then income/floor), on the
set it is made FROM, measured between the eras that are now available (clean-started common windows of scripts/t508_floor_levers.py: early 2010-05-20..2014-12-01, mid 2015-01-20..
2022-05-01, and our own tape 2022-06-01..2026-07-15).

WHAT IT DOES, per pair:
  1. CANDIDATES (--candidates): the pool of the passport campaign (run_catalog/<campaign>/*.json.gz, 100 configs; EURCAD's V9 pool has 2500, a random sample of 120 is judged), the passport
     gate of the campaign (champion_judge, "lab-4y": structural, not money) applied; at most N random gate-passers (fixed seed) and the champion. With fewer than 8 passers the gate is
     NOT applied and the report says so in words. The candidate's patch is its config against the champion's, spread_pad_pips untouched (Dukascopy carries its own spread).
  2. RUNS (--run, --one): early and mid eras, locally, from a clean account (t485_reserve.run_history with the patch, saved in logs/t485_hist/pool); one fresh process per run, the
     launcher starts the next one only when the machine has the memory (a run peaks at 10-30 GB, the machine has 80).
  3. OUR TAPE (--farm): the same candidates (with the book pad, as the campaign ran them) on the farm with per-side curves, window 2022-06-01..2026-07-15.
  4. REPORT (--report): ONE metric in every era (yearly income/floor, liquidation income, piggy floor); scripts/rank_signal.py in all six directions between the three eras (allowed
     only at rho > 0.4 AND drift/spread < 1.0); the champion's rank in each era; the top five of era A against the median of all candidates in era B, both directions.

T-528 STAGE 0b - THE FRESH SOURCE (--source fresh; the default, pool, is unchanged word for word). Design dn-05 (docs/reports/cloud_dn-05-campaign-design.md 3.0-3.7, finding F7): the pool above was
picked by TPE and by the passport gate on OUR tape, so it is a narrow, selected sample and "the ranking does not transfer" may be an artefact of it. The fresh source is the control: N configs
(default 60 a pair) drawn i.i.d. UNIFORM from the whole band of the geometry the campaign searches - no Optuna/TPE, no passport gate, no selection of any kind (CLAUDE.md, "ask whether the ranking
carries signal": the pre-check is computed on the set the search is made FROM). Everything downstream (--run, --farm, --report) reads the fresh set exactly as it reads the pool.
  fields   FRESH_FIELDS, per side: grid_step_base_pips 2-50, take_proffit_base_pips 5-40, multi_lots_factor_base 1.0-2.5, mult_stop_base 0..min(37, the side's max_open_orders), mult_start_base 2-8,
           grid_level2_start_base 0-15, multi_lots_level2_start_base 0-14, multi_lots_level2_corr_base 0.0-0.05 (16 dimensions, design 3.1). The bands are python_bridge.search_space's own
           (config.SEARCH_BANDS FX, LADDER_BANDS, the sane multi_lots_factor band) and the draw goes through its suggest_config(), so the coupled rules and structural repairs of the campaign sampler
           hold for every config (mult_stop <= max_open_orders, a level-2 start above its level-1 twin). Only the TP floor is narrower than the campaign's band (2 -> 5 pips, --tp-floor): below 5 a
           config is an upper estimate (config.py, T-120) and the cost world, not the market, ranks it between eras (design F6).
  frozen   every other field keeps the champion's value (lots_base, the lot cap, the step and lot increments, the tiered takes, the regime knobs, the spread gate): design 3.1, a dimension without
           a prior only multiplies the winner's curse.
  filter   SupervisorConfig.validate() only (EA correctness; a rejected draw is drawn again). NOT applied: the passport gate, and the margin pre-flight of the campaign (a capital gate at its
           90 000 deposit - the history eras run at 1e7 and capital is bought, not selected).
  draw     candidate k of pair SYM and seed S comes from random.Random("SYM:S:k:try"): the same seed gives the same set, N = 60 is a prefix of N = 100, names are f_<sha1 of the patch>[:8] (never c_).
  files    logs/t509/fresh_<SYM>.json (the shape of candidates_<SYM>.json, plus source, seed, fields, bounds, champion_ref), farm catalog run_catalog/T528_FRESH/<SYM>, metric cache
           logs/t509/metrics_fresh_<SYM>.json; the run documents share logs/t485_hist/pool (the names differ). A saved fresh file of ANOTHER draw (seed, floor, fields, champion) is never overwritten.

    python -X utf8 scripts/t509_rank_transfer.py --mini EURCAD            # judged mini-run: the patch path against the champion's own run
    python -X utf8 scripts/t509_rank_transfer.py --candidates EURCAD
    python -X utf8 scripts/t509_rank_transfer.py --run EURCAD --workers 2
    python -X utf8 scripts/t509_rank_transfer.py --farm EURCAD
    python -X utf8 scripts/t509_rank_transfer.py --report EURCAD,USDCAD --write docs/reports/T509_rank_transfer.txt
    python -X utf8 scripts/t509_rank_transfer.py --candidates USDJPY --source fresh --n 60 --seed 1004
    python -X utf8 scripts/t509_rank_transfer.py --run USDJPY --source fresh --workers 2
    python -X utf8 scripts/t509_rank_transfer.py --farm USDJPY --source fresh
    python -X utf8 scripts/t509_rank_transfer.py --report USDJPY,NZDCHF,GBPCAD --source fresh --write docs/reports/T528_fresh_0b.txt
    python -X utf8 scripts/t509_rank_transfer.py --farm USDJPY --source fresh --pad0          # E3: the same candidates on our tape with the book pad off (own catalog and study)
    python -X utf8 scripts/t509_rank_transfer.py --e3 USDJPY --source fresh --write docs/reports/T528_e3_USDJPY.txt     # E3 judge: rho of the yearly ratio, pad against pad 0
    python -X utf8 scripts/t509_rank_transfer.py --self-test
"""
# table:ok - the table is descriptive of a ranking measure, not a lever verdict
from __future__ import annotations

import argparse
import glob
import gzip
import hashlib
import io
import itertools
import json
import os
import random
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (ROOT, os.path.join(ROOT, "scripts")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

STORE = os.path.join(ROOT, "logs", "t509")
SUB = "pool"                                  # logs/t485_hist/pool: not history, not arms
OURS = ("2022-06-01", "2026-07-15")
SEED = 509
GATE_MIN = 8                                  # fewer gate-passers than this: the gate is not applied (and the report says so)
RESERVE_MB = 14000.0                          # memory left for everything else while a run starts
FARM_CATALOG = os.path.join(ROOT, "run_catalog", "T509_POOL")
#: the orchestrator of the extra legs (scripts/t508_extra_legs.py) raises this flag while it waits for memory and while its engine runs; this launcher starts nothing new then
#: (the machine has 80 GB: two runs of ours at their peaks plus one of its own would not fit). A flag older than two hours is a dead orchestrator's and is ignored.
YIELD = os.path.join(STORE, "YIELD")
YIELD_STALE_S = 7200.0


def yielding(path: str = None, now: float = None) -> bool:
    path = path or YIELD
    try:
        return (now if now is not None else time.time()) - os.path.getmtime(path) < YIELD_STALE_S
    except OSError:
        return False
DIRECTIONS = (("early", "mid"), ("mid", "early"), ("early", "ours"), ("ours", "early"), ("mid", "ours"), ("ours", "mid"))

#: candidate sources. "pool" = the passport campaign's pool (T-509, the default, unchanged); "fresh" = a fresh wide random draw (T-528 stage 0b, see the module doc).
SOURCES = ("pool", "fresh")
FRESH_PREFIX = "f_"                           # fresh candidate names; the pool's are c_<hash>, so the two sets never meet in the run store, the farm catalog or the metric cache
FRESH_SEED = 1004                             # the T-528 launch of 04.10.2026
FRESH_N = 60                                  # candidates a pair at stage 0b (design dn-05, 3.6)
FRESH_TP_FLOOR = 5                            # pips: the campaign's FX band starts at 2 (config.SEARCH_BANDS), below 5 a config is an upper estimate and the cost world ranks it between eras (design F6)
FRESH_MAX_TRIES = 50                          # draws of ONE candidate index before the index is skipped (validate() refused 0 of 4500 draws around three champions, 04.10)
FARM_CATALOG_FRESH = os.path.join(ROOT, "run_catalog", "T528_FRESH")
FARM_CATALOG_FRESH_PAD0 = os.path.join(ROOT, "run_catalog", "T528_FRESH_PAD0")     # E3 (design dn-05 3.7): the same fresh set on OUR tape with the book pad taken OFF (spread_pad_pips 0.0)
FARM_STUDY = {"pool": "t509_rank_transfer", "fresh": "t528_fresh", "fresh_pad0": "t528_fresh_pad0"}      # the study name of the farm dispatch: card field and scratch directory
#: the 16 dimensions of the campaign's geometry (design 3.1), per side. The ORDER is part of the draw's identity: it fixes which random number feeds which field.
FRESH_FIELDS = tuple("%s_%s" % (base, side) for base in ("grid_step_base_pips", "take_proffit_base_pips", "multi_lots_factor_base", "mult_stop_base", "mult_start_base",
                                                       "grid_level2_start_base", "multi_lots_level2_start_base", "multi_lots_level2_corr_base") for side in ("buy", "sell"))


def cand_path(sym: str, source: str = "pool") -> str:
    """logs/t509/candidates_<SYM>.json (the pool, T-509) or logs/t509/fresh_<SYM>.json (the fresh wide draw, T-528)."""
    if source not in SOURCES:
        raise ValueError("unknown candidate source %r (known: %s)" % (source, ", ".join(SOURCES)))
    return os.path.join(STORE, ("fresh_%s.json" if source == "fresh" else "candidates_%s.json") % sym)


def name_of(path: str) -> str:
    return "c_" + os.path.basename(path).split(".")[0].split("_")[-1]


def patch_of(cand: dict, champ: dict) -> dict:
    """The candidate's config AGAINST the champion's: every field that differs, minus the symbol and the spread pad (Dukascopy carries its own spread, and the history
    runs of T-508 ran the card's config as it is)."""
    return {k: v for k, v in cand.items() if k not in ("symbol", "spread_pad_pips") and champ.get(k) != v}


def pool_paths(sym: str) -> list:
    import t274_honest_pool as H
    d = H.pool_dir(sym, "robo")
    return sorted(p for p in glob.glob(os.path.join(d, "*.json")) + glob.glob(os.path.join(d, "*.json.gz")) if "experiment_manifest" not in os.path.basename(p))


def pick(sym: str, n: int = 30, sample: int = 120, seed: int = SEED, log=print) -> dict:
    """The candidate set of a pair (see the module doc). Saved to logs/t509/candidates_<SYM>.json; the champion is always in, under the name "champion"."""
    from python_bridge.catalog import cardfile
    import t215_realmoney as rm
    import t274_honest_pool as H
    rm.set_profile("robo")
    champ_path = str(cardfile.resolve(rm.champion_of(sym)["source"]))
    champ = dict(cardfile.read_json(champ_path)["config"])
    paths = [p for p in pool_paths(sym) if os.path.abspath(p) != os.path.abspath(champ_path)]
    rng = random.Random("%s:%d" % (sym, seed))
    rng.shuffle(paths)
    drawn = paths[:sample]
    log("[T-509] %s: пул %d файлов, судим ворота у %d случайных" % (sym, len(paths) + 1, len(drawn)))
    champ_card = cardfile.read_json(champ_path)
    champ_gate = bool(H.passport_of(champ_card, sym, "champion"))
    gate, cfgs = {}, {}
    for p in drawn:
        card = cardfile.read_json(p)
        nm = name_of(p)
        cfgs[nm] = dict(card.get("config") or {})
        gate[nm] = bool(H.passport_of(card, sym, nm))
    drawn = [p for p in drawn if patch_of(cfgs[name_of(p)], champ)]          # a config equal to the champion is the champion, not a candidate
    passers = [name_of(p) for p in drawn if gate[name_of(p)]]
    if len(passers) >= GATE_MIN:
        chosen, note = passers[:n - 1], "ворота кампании применены: прошли %d из %d судимых" % (len(passers), len(drawn))
    else:
        chosen, note = [name_of(p) for p in drawn[:n - 1]], ("ВОРОТА НЕ ПРИМЕНЕНЫ: прошли только %d из %d судимых (меньше %d)%s, взята случайная выборка пула - ранжирование "
                                                           "кампании (ворота, затем доход/пол) этим набором НЕ воспроизведено" % (
                                                               len(passers), len(drawn), GATE_MIN, "" if champ_gate else "; сам чемпион пула ворота lab-4y не проходит (карточки этой кампании "
                                                               "судье не подходят)"))
    out = {"symbol": sym, "seed": seed, "pool": len(paths) + 1, "judged": len(drawn), "passers": len(passers), "gate_applied": len(passers) >= GATE_MIN, "champion_gate": champ_gate, "note": note,
           "champion": "champion", "chosen": ["champion"] + chosen, "patch": {nm: patch_of(cfgs[nm], champ) for nm in chosen},
           "padded": {nm: dict({k: v for k, v in cfgs[nm].items() if k != "symbol"}, spread_pad_pips=rm.book_pad(sym, "robo")) for nm in chosen},
           "champion_padded": rm.champion_config(sym, "robo")}
    os.makedirs(STORE, exist_ok=True)
    with io.open(cand_path(sym), "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False)
    log("[T-509] %s: %s; кандидатов %d (с чемпионом); сохранено %s" % (sym, note, len(out["chosen"]), os.path.basename(cand_path(sym))))
    return out


class _UniformTrial:
    """The part of optuna.Trial that python_bridge.search_space.suggest_config() calls, answered by plain i.i.d. uniform draws from a seeded random.Random (design dn-05 3.0: a fresh plain-random set,
    never a sampler that learns from a fold). Integers are inclusive at both ends and floats uniform on [low, high], as optuna's RandomSampler draws them; a step puts a float on its grid."""

    def __init__(self, rng: random.Random):
        self.rng = rng

    def suggest_float(self, name, low, high, *, step=None, log=False):
        if log:
            raise ValueError("%s: a log-scale draw is not part of the fresh source" % name)
        low, high = float(low), float(high)
        if step:
            return round(low + step * self.rng.randint(0, max(0, int(round((high - low) / step)))), 10)
        return self.rng.uniform(low, high)

    def suggest_int(self, name, low, high, *, step=1, log=False):
        if log:
            raise ValueError("%s: a log-scale draw is not part of the fresh source" % name)
        low, high = int(low), int(high)
        return low + step * self.rng.randint(0, max(0, (high - low) // step))

    def suggest_categorical(self, name, choices):
        return self.rng.choice(list(choices))


def _baseline_config(sym: str, champ: dict):
    """The champion's card config as a SupervisorConfig, built the way run_one_trial builds it (unknown keys dropped, the symbol supplied): the object whose fields the fresh draw changes."""
    import dataclasses
    from python_bridge.config import SupervisorConfig
    names = {f.name for f in dataclasses.fields(SupervisorConfig)}
    return SupervisorConfig(**{k: v for k, v in champ.items() if k in names and k != "symbol"}, symbol=sym)


def fresh_bounds(sym: str, base, fields: tuple = FRESH_FIELDS, tp_floor: int = FRESH_TP_FLOOR) -> dict:
    """{field: (lo, hi)}: the DECLARED band of every drawn field (python_bridge.search_space.param_catalog - the bounds suggest_config() itself reads), the take narrowed to start at tp_floor.
    The effective top of mult_stop and of the level starts is lower when the side's max_open_orders is (the coupled rules of the sampler); the document records those caps beside the bands."""
    from python_bridge import search_space as SS
    rows = {r["field"]: r for r in SS.param_catalog(sym, base)}
    out = {}
    for f in fields:
        r = rows.get(f)
        if r is None or r["lo"] is None or r["hi"] is None:
            raise SystemExit("[T-528] поле %s: у поиска нет полосы по нему - свежий набор его не тянет" % f)
        lo, hi = r["lo"], r["hi"]
        if f.startswith("take_proffit_base_pips_"):
            lo = max(lo, tp_floor)
            if lo > hi:
                raise SystemExit("[T-528] нижняя граница take %s выше верхней полосы %s" % (tp_floor, hi))
        out[f] = (lo, hi)
    return out


def fresh_name(sym: str, patch: dict) -> str:
    """f_<8 hex of the sha1 of the symbol and the patch>: the same config always has the same name, and no pool candidate (c_<hash>) can share it."""
    blob = json.dumps({"symbol": sym, "patch": patch}, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    return FRESH_PREFIX + hashlib.sha1(blob.encode("ascii")).hexdigest()[:8]


def fresh_draw(base, sym: str, n: int = FRESH_N, seed: int = FRESH_SEED, tp_floor: int = FRESH_TP_FLOOR, fields: tuple = FRESH_FIELDS) -> dict:
    """N distinct configs around the baseline `base` (the champion's SupervisorConfig): the `fields` drawn i.i.d. uniform over their bands through search_space.suggest_config() (its coupled rules and
    structural repairs are the campaign's own), every other field left as it is. Candidate k is drawn by random.Random("SYM:SEED:k:try"): the set depends on (symbol, seed, fields, tp_floor, baseline)
    and on nothing else, and the first N of a longer draw are the shorter draw. A draw SupervisorConfig.validate() refuses is drawn again (try 1, 2, ...); a config equal to the baseline or to an earlier
    candidate is skipped. Returns {names, patch: {name: {field: value}}, tries, invalid, indices}; a patch holds the fields that differ from `base`."""
    import dataclasses
    from python_bridge import search_space as SS
    bad = base.validate()
    if bad:
        raise SystemExit("[T-528] %s: конфиг чемпиона не проходит validate (%s) - свежий набор от него не строится" % (sym, "; ".join(bad)[:300]))
    narrowed = {f: b for f, b in fresh_bounds(sym, base, fields, tp_floor).items() if f.startswith("take_proffit_base_pips_")}
    skip = ("symbol", "timeframe", "spread_pad_pips")                       # the pad is the farm book's, never part of a history patch (Dukascopy carries its own spread)
    names, patches = [], {}
    tries = invalid = k = 0
    while len(names) < n:
        if k >= 20 * n + 1000:
            raise SystemExit("[T-528] %s: за %d номеров набрано %d кандидатов из %d - набор вырожден" % (sym, k, len(names), n))
        cfg = None
        for t in range(FRESH_MAX_TRIES):
            tries += 1
            c = SS.suggest_config(_UniformTrial(random.Random("%s:%d:%d:%d" % (sym, seed, k, t))), sym, base.timeframe, base.use_probe,
                                  active_fields=fields, baseline=base, field_bounds=narrowed)
            if c.validate():
                invalid += 1
                continue
            cfg = c
            break
        k += 1
        if cfg is None:
            continue
        patch = {f.name: getattr(cfg, f.name) for f in dataclasses.fields(cfg) if f.name not in skip and getattr(cfg, f.name) != getattr(base, f.name)}
        nm = fresh_name(sym, patch)
        if not patch or nm in patches:
            continue
        names.append(nm)
        patches[nm] = patch
    return {"names": names, "patch": patches, "tries": tries, "invalid": invalid, "indices": k}


def fresh_doc(sym: str, champ: dict, pad: float, champion_padded: dict, ref: tuple, n: int = FRESH_N, seed: int = FRESH_SEED, tp_floor: int = FRESH_TP_FLOOR,
              fields: tuple = FRESH_FIELDS) -> dict:
    """The candidates document of the fresh source - the shape of pick()'s, so that run_one, run_pair, farm_jobs, metrics and report read it unchanged. `champ` = the champion's card config,
    `pad` = the book pad of the farm configs (the history runs take the patch alone), `champion_padded` = the champion's farm config, `ref` = (catalog, run_id8) of the champion the patches are
    relative to."""
    base = _baseline_config(sym, champ)
    d = fresh_draw(base, sym, n, seed, tp_floor, fields)
    names = d["names"]
    return {"symbol": sym, "source": "fresh", "seed": seed, "n": n, "tp_floor": tp_floor, "fields": list(fields),
            "bounds": {f: list(b) for f, b in fresh_bounds(sym, base, fields, tp_floor).items()},
            "coupled_caps": {"max_open_orders_base_buy": base.max_open_orders_base_buy, "max_open_orders_base_sell": base.max_open_orders_base_sell},
            "champion_ref": {"catalog": ref[0], "run_id": ref[1]},
            "draw": {"indices": d["indices"], "tries": d["tries"], "invalid": d["invalid"]},
            "gate_applied": False,
            "note": ("свежий широкий случайный набор (T-528, этап 0б): %d кандидатов, равномерно по полосам %d полей, сид %d, take от %d pips; БЕЗ ворот паспорта и БЕЗ отбора - это не пул кампании"
                     % (len(names), len(fields), seed, tp_floor)),
            "champion": "champion", "chosen": ["champion"] + names, "patch": d["patch"],
            "padded": {nm: dict({k: v for k, v in dict(champ, **d["patch"][nm]).items() if k != "symbol"}, spread_pad_pips=pad) for nm in names},
            "champion_padded": champion_padded}


def fresh_pick(sym: str, n: int = FRESH_N, seed: int = FRESH_SEED, tp_floor: int = FRESH_TP_FLOOR, log=print) -> dict:
    """The fresh candidate set of a pair, saved to logs/t509/fresh_<SYM>.json (see the module doc); the champion is always in, under the name "champion". The same draw rewrites its file (a longer N
    extends it); a saved file of ANOTHER draw (seed, floor, fields or champion) is refused and left as it is - run documents and farm cards are named after its candidates."""
    from python_bridge.catalog import cardfile
    import t215_realmoney as rm
    import t485_reserve as R
    rm.set_profile("robo")
    champ = dict(cardfile.read_json(str(cardfile.resolve(rm.champion_of(sym)["source"])))["config"])
    doc = fresh_doc(sym, champ, rm.book_pad(sym, "robo"), rm.champion_config(sym, "robo"), R.champion_ref(sym), n, seed, tp_floor)
    path = cand_path(sym, "fresh")
    try:
        with io.open(path, encoding="utf-8") as f:
            old = json.load(f)
    except (OSError, ValueError):
        old = None
    if isinstance(old, dict):
        gap = [k for k in ("seed", "tp_floor", "fields", "champion_ref") if old.get(k) != doc.get(k)]
        if gap:
            raise SystemExit("[T-528] %s: %s уже лежит и это ДРУГОЙ набор (различаются: %s) - он не перезаписывается; убрать его в сторону руками" % (sym, os.path.basename(path), ", ".join(gap)))
    os.makedirs(STORE, exist_ok=True)
    tmp = path + ".tmp"
    with io.open(tmp, "w", encoding="utf-8") as f:
        json.dump(doc, f, ensure_ascii=False)
    os.replace(tmp, path)
    log("[T-528] %s: %s; в файле %d с чемпионом, validate отбраковал %d из %d попыток; сохранено %s" % (
        sym, doc["note"], len(doc["chosen"]), doc["draw"]["invalid"], doc["draw"]["tries"], os.path.basename(path)))
    return doc


def load_cands(sym: str, source: str = "pool") -> dict:
    with io.open(cand_path(sym, source), encoding="utf-8") as f:
        return json.load(f)


def _cands(sym: str, source: str) -> dict:
    """load_cands of the given source; the pool is asked exactly as before the fresh source existed (one argument)."""
    return load_cands(sym) if source == "pool" else load_cands(sym, source)


def era_window(era: str) -> tuple:
    import t508_floor_levers as T
    return T.COMMON_ERA[era]


def run_path(sym: str, era: str, name: str) -> str:
    import t485_reserve as R
    d0, d1 = era_window(era)
    return R.hist_path(sym, d0, d1, arm=name, sub=SUB)


def run_one(sym: str, era: str, name: str, log=print, source: str = "pool") -> str:
    """One candidate on one era, a clean account (t485_reserve.run_history with the patch). The champion is not run here: its common-window run exists (T-508)."""
    import t485_reserve as R
    c = _cands(sym, source)
    patch = c["patch"].get(name)
    if patch is None:
        raise SystemExit("[T-509] %s: кандидата %s нет в наборе" % (sym, name))
    if not patch:
        raise SystemExit("[T-509] %s: кандидат %s равен чемпиону (пустая правка), его прогон - прогон чемпиона" % (sym, name))
    d0, d1 = era_window(era)
    # dw-11 M5: resume only a document of THIS patch on THIS champion; a stale one is moved aside by R.resume
    if R.resume(run_path(sym, era, name), R.doc_identity(sym, patch), log=log):
        return run_path(sym, era, name)
    return R.run_history(sym, d0, d1, log=log, config_patch=patch, arm=name, sub=SUB)


def expected_peak_mb(sym: str, era: str) -> float:
    """What a run of this pair and era is likely to need: the champion's own run of the era (peak memory recorded in its document) with a quarter on top."""
    try:
        import t508_floor_levers as T
        d = T._common_view(T._era_pick(T.era_docs(sym, False))[era], era)
        return float(d.get("peak_memory_mb") or 15000.0) * 1.25
    except Exception:                                           # noqa: BLE001
        return 20000.0


def mem_ok(need_mb: float, avail_mb=None) -> bool:
    if avail_mb is None:
        import psutil
        avail_mb = psutil.virtual_memory().available / 2 ** 20
    return avail_mb >= need_mb + RESERVE_MB


def child_argv(sym: str, era: str, name: str, source: str = "pool") -> list:
    """The command line of the one-run worker (--one) that run_pair starts: the pool's is unchanged word for word, the fresh source adds --source fresh."""
    return [sys.executable, "-u", "-X", "utf8", os.path.abspath(__file__), "--one", sym, era, name] + ([] if source == "pool" else ["--source", source])


def run_pair(sym: str, eras: list, workers: int, log=print, starter=None, poll=15.0, sleep=time.sleep, avail=None, expected=expected_peak_mb, source: str = "pool") -> int:
    """All candidate runs of the pair on the eras, `workers` at a time, a new one only when the machine has the memory; a failed run is logged and left (resumable)."""
    import t485_reserve as R
    c = _cands(sym, source)
    cat, rid = R.champion_ref(sym)
    # dw-11 M5: a saved run counts as done only when it carries this candidate's current patch and this champion
    todo = [(e, nm) for e in eras for nm in c["chosen"] if nm not in ("champion", "noop")
            and not R.resume(run_path(sym, e, nm), {"catalog": cat, "run_id": rid, "config_patch": c["patch"].get(nm) or {}}, log=log)]
    log("[T-509] %s: прогонов осталось %d из %d" % (sym, len(todo), len(eras) * (len(c["chosen"]) - 1)))
    live, failed = [], []
    t_idle = time.time()
    start = starter or (lambda e, nm: subprocess.Popen(child_argv(sym, e, nm, source), cwd=ROOT,
                                                       stdout=open(os.path.join(STORE, "run_%s_%s_%s.log" % (sym, e, nm)), "a", encoding="utf-8"), stderr=subprocess.STDOUT))
    while todo or live:
        for p, e, nm in list(live):
            rc = p.poll()
            if rc is not None:
                live.remove((p, e, nm))
                if rc != 0:
                    failed.append((e, nm, rc))
                    log("[T-509] %s %s %s: код %d" % (sym, e, nm, rc))
        while todo and len(live) < workers and not yielding() and mem_ok(expected(sym, todo[0][0]), avail() if avail else None):
            e, nm = todo.pop(0)
            live.append((start(e, nm), e, nm))
            t_idle = time.time()
        if todo and not live and time.time() - t_idle > 3 * 3600.0:
            log("[T-509] %s: три часа нет памяти под прогон, осталось %d - выхожу (резюмируемо)" % (sym, len(todo)))
            return 5
        if todo or live:
            sleep(poll)
    log("[T-509] %s: готово, не прошло %d" % (sym, len(failed)))
    return 3 if failed else 0


def farm_jobs(c: dict, pad: float | None = None) -> dict:
    """The farm's job table of a candidates document: the champion first, then every candidate that has a padded config. "noop" is the mini-run's copy of the champion (no padded entry) and is never a job.
    `pad` (E3, T-528): a number replaces the book pad of EVERY job (the champion too, one world); None leaves the documents' configs untouched."""
    jobs = {"champion": c["champion_padded"]}
    jobs.update({nm: c["padded"][nm] for nm in c["chosen"] if nm not in ("champion", "noop")})
    if pad is not None:
        jobs = {nm: dict(cfg, spread_pad_pips=pad) for nm, cfg in jobs.items()}
    return jobs


FARM_RETRIES = 2


def dispatch_retry(dispatch, retries: int = FARM_RETRIES, log=print, between=None):
    """Calls the resumable farm dispatch until nothing fails (at most 1 + retries calls); returns (results, failures of the last call). The dispatch skips every finished card, so a retry costs
    only the failed jobs. Paid for on 01.10: after a clean warm-up one job of 30 died with 'unresolved tick-history holes' on the conversion pair (the quality-report stamping races across
    farm workers, the T-351 class) and the other 29 passed on the same tape - a second call finds the stamped report. A failure that repeats is not a race and is returned."""
    res, fail = {}, {}
    for attempt in range(1 + retries):
        if attempt and between is not None:
            between()
        r, fail = dispatch()
        res.update(r)
        if not fail:
            break
        log("[T-509] ферма: отказ %d, попытка %d из %d: %s" % (len(fail), attempt + 1, 1 + retries,
                                                              "; ".join("%s: %s" % (k, (str(v).strip().splitlines() or [""])[-1][:200]) for k, v in fail.items())))
    return res, fail


def farm_catalog(source: str = "pool", pad0: bool = False) -> str:
    """The farm catalog directory of a candidate source: run_catalog/T509_POOL (the pool) or run_catalog/T528_FRESH (the fresh set); the cards of a pair live in <catalog>/<SYM>.
    pad0 (E3, only the fresh set): run_catalog/T528_FRESH_PAD0, the same candidates with the book pad taken off."""
    if pad0:
        if source != "fresh":
            raise ValueError("pad0 belongs to the fresh source (E3 of T-528)")
        return FARM_CATALOG_FRESH_PAD0
    return FARM_CATALOG_FRESH if source == "fresh" else FARM_CATALOG


def farm_ours(sym: str, log=print, source: str = "pool", pad0: bool = False) -> int:
    """The candidates on OUR tape on the farm, with the book pad (as the campaign ran them) and per-side curves; the champion with them (one driver, one world). A fresh candidate is dispatched
    exactly as a pool candidate is (farm_jobs reads both documents the same way); only the catalog directory and the study name differ. pad0 (E3): the same jobs with spread_pad_pips 0.0, in
    their own catalog and study, so that the two worlds never share a card."""
    import t215_realmoney as rm
    import farm_cache_warm as FW
    from python_bridge.catalog import cardfile
    from python_bridge.fleet_policy import mem_per_worker_for
    from python_bridge.study import dispatch_configs
    rm.set_profile("robo")
    c = _cands(sym, source)
    jobs = farm_jobs(c, 0.0 if pad0 else None)
    cat = os.path.join(farm_catalog(source, pad0), sym)
    os.makedirs(cat, exist_ok=True)

    def warm():
        ok, lines = FW.warm(sym, OURS[0], OURS[1])
        for ln in lines:
            log("[прогрев] %s" % ln)
    warm()
    res, fail = dispatch_retry(lambda: dispatch_configs(FARM_STUDY["fresh_pad0" if pad0 else source], jobs, sym, OURS[0], OURS[1], rm.flags_for("control"), cat,
                                                        mem_per_worker_mb=mem_per_worker_for(sym, OURS[0], OURS[1]), local_per_worker_gb=3.0, local_cap=0, job_timeout=14400,
                                                        allow_local_fallback=False, remote_max_workers=10), log=log, between=warm)
    if fail:
        log("[T-509] ферма: отказ %s" % fail)
        return 2
    log("[T-509] ферма %s: %d карточек в %s" % (sym, len(jobs), cat))
    return 0


def _metric(doc: dict, a: int, b: int):
    import t508_floor_levers as T
    leg = T._cut(T._leg(doc), a, b)
    m = T.measure(leg)
    years = (b - a) / T._YEAR
    return {"yearly": (m["income"] / years) / m["floor"] if m["floor"] > 0 else None, "income": m["income"], "floor": m["floor"], "trades": m["trades"]}


def _load_gz(path: str):
    with gzip.open(path, "rt", encoding="utf-8") as f:
        return json.load(f)


#: bump when _metric or t508_floor_levers.measure change meaning: cells cached under an older version are recomputed.
#: 2 = T-522 (02.10): a closed hour carries the last live floating (measure() of a window that ends on a closed hour sees the open basket) and the dw-11 floor fixes; cells cached as 1 served the old income (dw-12 A-F1)
METRIC_V = 2


def _stamp(path: str) -> list:
    st = os.stat(path)
    return [st.st_size, st.st_mtime_ns]


def cache_path(sym: str, source: str = "pool") -> str:
    """The metric cache of a pair's candidates: metrics_<SYM>.json (the pool) or metrics_fresh_<SYM>.json (the fresh set, T-528)."""
    if source not in SOURCES:
        raise ValueError("unknown candidate source %r (known: %s)" % (source, ", ".join(SOURCES)))
    return os.path.join(STORE, "metrics_%s.json" % sym if source == "pool" else "metrics_%s_%s.json" % (source, sym))      # every other source has its OWN file: a later report of 'ceil' / 'ceilp' must not write into the pool's cache (reader round 6, R6-E8)


def _cache_file(sym: str, source: str) -> str:
    """cache_path of the given source; the pool is asked exactly as before the fresh source existed (one argument)."""
    return cache_path(sym) if source == "pool" else cache_path(sym, source)


def cache_load(sym: str, source: str = "pool") -> dict:
    try:
        with io.open(_cache_file(sym, source), encoding="utf-8") as f:
            d = json.load(f)
        return d["cells"] if d.get("v") == METRIC_V else {}
    except (OSError, ValueError, KeyError):
        return {}


def cache_save(sym: str, cells: dict, source: str = "pool") -> None:
    tmp = _cache_file(sym, source) + ".tmp"
    with io.open(tmp, "w", encoding="utf-8") as f:
        json.dump({"v": METRIC_V, "cells": cells}, f)
    os.replace(tmp, _cache_file(sym, source))


def cached_cell(cells: dict, key: str, path: str, compute, save=lambda: None):
    """One metric cell through the cache: reused while the source file's (size, mtime) are unchanged, else computed and stored at once (a long report that dies keeps the work it did).
    The floor of a cell is a search over the piggy-bank machine (seconds per cell, ~90 cells per pair): a final report over nine pairs must not recompute what an interim one already did."""
    st = _stamp(path)
    hit = cells.get(key)
    if hit is not None and hit.get("stamp") == st:
        return hit["m"]
    m = compute()
    cells[key] = {"stamp": st, "m": m}
    save()
    return m


def metrics(sym: str, log=print, source: str = "pool") -> dict:
    """{name: {era: {yearly, income, floor, trades}}} of the candidates that have the era's run. The champion's early and mid come from its common-window documents (T-508)."""
    import t508_floor_levers as T
    from python_bridge.catalog import cardfile
    c = _cands(sym, source)
    c["chosen"] = [nm for nm in c["chosen"] if nm != "noop"]                    # the mini-run's no-op candidate IS the champion: never a second copy of it in the table
    out = {nm: {} for nm in c["chosen"]}
    cells = cache_load(sym, source)
    save = lambda: cache_save(sym, cells, source)                               # noqa: E731
    picks = T._era_pick(T.era_docs(sym, False))
    for era in ("early", "mid"):
        d0, d1 = T.COMMON_ERA[era]
        a, b = T._ep(d0), T._ep(d1)
        if era in picks:
            out["champion"][era] = _metric(T._common_view(picks[era], era), a, b)
        for nm in c["chosen"]:
            if nm == "champion":
                continue
            p = run_path(sym, era, nm)
            if os.path.exists(p):
                out[nm][era] = cached_cell(cells, "%s|%s|%d|%d" % (nm, era, a, b), p, lambda p=p, a=a, b=b: _metric(_load_gz(p), a, b), save)
    a, b = T._ep(OURS[0]), T._ep(OURS[1])
    for nm in c["chosen"]:
        p = None
        for ext in (".json.gz", ".json"):
            q = os.path.join(farm_catalog(source), sym, nm + ext)
            if os.path.exists(q):
                p = q
                break
        if p:
            def one(p=p):
                doc = T._doc_of_card(cardfile.read_json(p), p)
                return _metric(doc, a, b) if doc else None
            m = cached_cell(cells, "%s|ours|%d|%d" % (nm, a, b), p, one, save)
            if m:
                out[nm]["ours"] = m
    return out


def ours_yearly(sym: str, names: list, catalog: str) -> dict:
    """{name: yearly income/floor on OUR tape} of the candidates that have a farm card in `catalog` (the cards of a pair live in <catalog>/<SYM>), read the way metrics() reads them."""
    import t508_floor_levers as T
    from python_bridge.catalog import cardfile
    a, b = T._ep(OURS[0]), T._ep(OURS[1])
    out = {}
    for nm in names:
        for ext in (".json.gz", ".json"):
            q = os.path.join(catalog, sym, nm + ext)
            if os.path.exists(q):
                doc = T._doc_of_card(cardfile.read_json(q), q)
                m = _metric(doc, a, b) if doc else None
                if m and m["yearly"] is not None:
                    out[nm] = m["yearly"]
                break
    return out


def e3_padworld(sym: str, reader=None) -> dict:
    """E3 (T-528 stage 0b, design dn-05 3.7): the SAME fresh candidates on OUR tape under the book pad and under pad 0 - does the cost world move the ranking between candidates? `reader` is
    ours_yearly (a stub in the self-test). Returns {n, rho, med_pad, med_zero, lower, tp_low_n, tp_low_rho}; rho is Spearman over the candidates present in BOTH worlds (None under 4)."""
    import rank_signal as RS
    reader = reader or ours_yearly
    c = _cands(sym, "fresh")
    names = [nm for nm in c["chosen"] if nm not in ("champion", "noop")]
    pad = reader(sym, names, farm_catalog("fresh"))
    zero = reader(sym, names, farm_catalog("fresh", True))
    both = [nm for nm in names if nm in pad and nm in zero]
    out = {"symbol": sym, "n": len(both), "rho": None, "med_pad": None, "med_zero": None, "lower": None, "tp_low_n": 0, "tp_low_rho": None, "missing": len(names) - len(both)}
    if not both:
        return out
    out["med_pad"], out["med_zero"] = RS._median([pad[nm] for nm in both]), RS._median([zero[nm] for nm in both])
    out["lower"] = sum(1 for nm in both if pad[nm] < zero[nm] - 1e-12)                    # the pad costs: the ratio with the pad is the lower one
    if len(both) >= 4:
        out["rho"] = RS.spearman([pad[nm] for nm in both], [zero[nm] for nm in both])
    low = [nm for nm in both if min(float(c["padded"][nm].get("take_proffit_base_pips_buy", 99)), float(c["padded"][nm].get("take_proffit_base_pips_sell", 99))) < 5]
    out["tp_low_n"] = len(low)
    if len(low) >= 4:
        out["tp_low_rho"] = RS.spearman([pad[nm] for nm in low], [zero[nm] for nm in low])
    return out


def render_e3(res: dict) -> str:
    """The E3 text with the prediction and its kill rule (design 3.7: rho >= 0.9 overall, < 0.8 among takes under 5 pips; rho < 0.8 overall = F6 is material)."""
    r = res["rho"]
    if r is None:
        verdict = "НЕ СУДИТСЯ: общих кандидатов %d (нужно не меньше 4)" % res["n"]
    elif r >= 0.9:
        verdict = "СБЫЛОСЬ: rho %.2f не ниже 0.9, мир издержек порядок кандидатов почти не двигает" % r
    elif r >= 0.8:
        verdict = "ПРОМАХ ВНИЗ, но F6 не существенна: rho %.2f между 0.8 и 0.9" % r
    else:
        verdict = "F6 СУЩЕСТВЕННА (убивает): rho %.2f ниже 0.8, межэпохные rho T-509 загрязнены миром издержек и пересчитываются в одном мире" % r
    tp = ("rho %.2f на %d" % (res["tp_low_rho"], res["tp_low_n"]) if res["tp_low_rho"] is not None
          else "НЕ ПРОВЕРЯЕМО: %d конфигов с take меньше 5 pips (набор с take от %d, дизайн 3.1)" % (res["tp_low_n"], FRESH_TP_FLOOR))
    return ("E3 %s (те же свежие кандидаты на нашей ленте, надбавка книги против нуля): в обоих мирах %d кандидатов (не хватает %d); Spearman rho годового отношения %s; "
            "медиана с надбавкой %s, без %s; с надбавкой ниже, чем без, у %s из %d. Среди take меньше 5 pips: %s. %s"
            % (res["symbol"], res["n"], res["missing"], "-" if r is None else "%.2f" % r,
               "-" if res["med_pad"] is None else "%.2f" % res["med_pad"], "-" if res["med_zero"] is None else "%.2f" % res["med_zero"],
               "-" if res["lower"] is None else res["lower"], res["n"], tp, verdict))


ERAS = ("early", "mid", "ours")


def _z(v: list):
    """Robust standardisation inside ONE era: (x - median) / IQR. The era's own level and spread are removed, so a shift COMMON to all candidates between eras is not read as drift
    (rank_signal's drift is the median |b - a|, uncentred: with eras whose floors differ 5-15 times it can refuse a ranking whose ORDER transfers). None when the IQR is zero."""
    import rank_signal as RS
    if len(v) < 4:
        return None
    q = RS._q(v, 0.75) - RS._q(v, 0.25)
    if not q:
        return None
    m = RS._median(v)
    return [(x - m) / q for x in v]


def perm_p(b: list, top: list) -> float:
    """The random-subset control of the pre-check, EXACT (no sampling): the share of ALL |top|-subsets of the candidates whose median in era B is >= the median of the chosen subset."""
    import rank_signal as RS

    def med(ix):
        return RS._median([b[i] for i in ix])
    obs = med(top)
    tot = hit = 0
    for comb in itertools.combinations(range(len(b)), len(top)):
        tot += 1
        hit += 1 if med(comb) >= obs - 1e-12 else 0
    return hit / tot


def _pair(table: dict, a_era: str, b_era: str, drop=(), standardise: bool = False) -> dict:
    """The pre-check between two eras over the candidates that have BOTH, plus the champion's rank in each and the top five of era A in era B (their gain in the RAW ratio over the median of all,
    and the exact share of random five-subsets that do at least as well). drop: names left out; standardise: the gate runs on per-era robust z-values (a reading, not the first verdict)."""
    import rank_signal as RS
    names = [nm for nm, v in table.items() if nm not in drop and a_era in v and b_era in v and v[a_era]["yearly"] is not None and v[b_era]["yearly"] is not None]
    a = [table[nm][a_era]["yearly"] for nm in names]
    b = [table[nm][b_era]["yearly"] for nm in names]
    raw_b = b
    if standardise:
        za, zb = _z(a), _z(b)
        if za is None or zb is None:
            return {"from": a_era, "to": b_era, "n": len(names), "signal": {"allowed": False, "verdict": "нулевой разброс"}}
        a, b = za, zb
    out = {"from": a_era, "to": b_era, "n": len(names), "signal": RS.signal(a, b, "%s->%s" % (a_era, b_era))}
    if "champion" in names:
        i = names.index("champion")
        out["champion_rank"] = (1 + sum(1 for x in a if x > a[i]), 1 + sum(1 for x in b if x > b[i]))
    if len(names) >= 8:
        top = sorted(range(len(names)), key=lambda k: -a[k])[:5]        # rank:ok - the top of era A IS the thing this pre-check judges (against the median of everybody in era B)
        tb = sorted(raw_b[k] for k in top)
        med = RS._median(raw_b)
        out["top5"] = {"median_top5_in_B": tb[2], "median_all_in_B": med, "gain": tb[2] - med, "p": perm_p(raw_b, top)}
    return out


def transfer(table: dict, a_era: str, b_era: str) -> dict:
    """The first verdict, as written into predict_1001: raw yearly ratios, the champion in the set."""
    return _pair(table, a_era, b_era)


def loeo(table: dict, held: str) -> dict:
    """Leave one era out: rank the candidates by the mean per-era robust z of the OTHER two eras, judge on the held-out one - the use a search over the long history would make of it.
    The champion is out in all three: its value on our tape is the winner of the campaign's own selection there (a comparator that saw the judging half), and in a pooled score it
    would be an in-sample point."""
    import rank_signal as RS
    others = [e for e in ERAS if e != held]
    names = [nm for nm, v in table.items() if nm != "champion" and all(e in v and v[e]["yearly"] is not None for e in ERAS)]
    out = {"held": held, "n": len(names)}
    if len(names) < 8:
        return out
    z = {}
    for e in ERAS:
        ze = _z([table[nm][e]["yearly"] for nm in names])
        if ze is None:
            return out
        z[e] = ze
    s = [sum(z[e][i] for e in others) / len(others) for i in range(len(names))]
    raw = [table[nm][held]["yearly"] for nm in names]
    out["signal"] = RS.signal(s, z[held], "loeo->%s" % held)
    top = sorted(range(len(names)), key=lambda k: -s[k])[:5]            # rank:ok - the pooled top IS what this pre-check judges
    tb = sorted(raw[k] for k in top)
    med = RS._median(raw)
    out["top5"] = {"median_top5_in_B": tb[2], "median_all_in_B": med, "gain": tb[2] - med, "p": perm_p(raw, top)}
    return out


def _fmt(r: dict) -> str:
    s = r.get("signal", {})
    t = r.get("top5")
    return "кандидатов %3d, rho %s, drift/spread %s -> %s%s" % (
        r["n"], ("%+.2f" % s["rho"]) if "rho" in s else "-", ("%.2f" % s["ratio"]) if s.get("ratio") is not None else "-", "РАЗРЕШЕНО" if s.get("allowed") else "запрещено",
        ("; топ-5: перевес %+.2f, доля случайных пятёрок не хуже %.3f" % (t["gain"], t["p"])) if t else "")


TARGET = 0.8            # the operator's yearly income/floor target (T-508)


def ceilings(table: dict, target: float = TARGET) -> dict:
    """Per era, what the candidate POOL can give at best: the best yearly ratio among the candidates (the champion and the no-op apart), the pool median, the champion's own value and how many
    candidates reach the target. {era: {best, best_name, median, champion, n, at_target}}; an era without a finite value is left out. It answers a question the rank pre-check does not:
    even a PERFECT selection inside this pool cannot beat its ceiling."""
    out = {}
    for e in ERAS:
        vals = {nm: v[e]["yearly"] for nm, v in table.items() if nm not in ("champion", "noop") and e in v and isinstance(v[e].get("yearly"), (int, float))
                and v[e]["yearly"] == v[e]["yearly"] and abs(v[e]["yearly"]) != float("inf")}
        if not vals:
            continue
        best = max(vals, key=lambda nm: (vals[nm], nm))
        s = sorted(vals.values())
        med = s[len(s) // 2] if len(s) % 2 else 0.5 * (s[len(s) // 2 - 1] + s[len(s) // 2])
        ch = table.get("champion", {}).get(e, {}).get("yearly")
        out[e] = {"best": vals[best], "best_name": best, "median": med, "champion": ch if isinstance(ch, (int, float)) else None, "n": len(vals),
                  "at_target": sum(1 for x in vals.values() if x >= target)}
    return out


def era_years(era: str) -> float:
    """Calendar years of the window the era was run on (the windows metrics() used)."""
    import datetime as dt
    d0, d1 = OURS if era == "ours" else era_window(era)
    return (dt.date.fromisoformat(d1) - dt.date.fromisoformat(d0)).days / 365.25


LONG_BARS = (0.2, 0.5)                          # the yearly income on survival capital that is counted, T-530


def long_run(table: dict, years: dict | None = None, bars: tuple = LONG_BARS) -> dict:
    """What a candidate earns on the capital that survives EVERY era (T-530: dn-01 D1 and dn-06 F2 re-measured on the cached cells). Two readings per candidate (champion and no-op apart,
    a candidate without three finite eras or with a non-positive largest floor is left out): STRESS = the yearly income on OUR tape / the largest of its three era floors (the 'ours' ratio
    re-divided by what the long history asked); POOLED = the income of the three eras / their years / the same largest floor (what 16 years of the config paid on the capital those years
    demanded). {"n", "stress": {best, best_name, median, champion, at: {bar: count}}, "pooled": {...}}; {} when no candidate qualifies.
    A LOWER-BOUND reading of capital: the clean-start windows leave out 2008-2010 and 2014-12-01..2015-01-20 (the SNB day), the true floors are higher (debt, owner T-531)."""
    years = years or {e: era_years(e) for e in ERAS}
    tot_years = sum(years[e] for e in ERAS)

    def finite(x):
        return isinstance(x, (int, float)) and x == x and abs(x) != float("inf")

    def of(cell_by_era):
        if not all(e in cell_by_era and all(finite(cell_by_era[e].get(k)) for k in ("yearly", "income", "floor")) for e in ERAS):
            return None
        fmax = max(cell_by_era[e]["floor"] for e in ERAS)
        if fmax <= 0:
            return None
        return (cell_by_era["ours"]["yearly"] * cell_by_era["ours"]["floor"] / fmax, sum(cell_by_era[e]["income"] for e in ERAS) / tot_years / fmax)

    vals = {nm: of(v) for nm, v in table.items() if nm not in ("champion", "noop")}
    vals = {nm: sp for nm, sp in vals.items() if sp is not None}
    if not vals:
        return {}
    ch = of(table["champion"]) if "champion" in table else None
    out = {"n": len(vals)}
    for k, key in ((0, "stress"), (1, "pooled")):
        xs = {nm: sp[k] for nm, sp in vals.items()}
        best = max(xs, key=lambda nm: (xs[nm], nm))
        s = sorted(xs.values())
        med = s[len(s) // 2] if len(s) % 2 else 0.5 * (s[len(s) // 2 - 1] + s[len(s) // 2])
        out[key] = {"best": xs[best], "best_name": best, "median": med, "champion": ch[k] if ch else None, "at": {b: sum(1 for x in xs.values() if x >= b) for b in bars}}
    return out


def spread_line(table: dict) -> str:
    """The spread of a candidate set in each era (printed for the fresh source): n, median, mean and sd of the yearly ratio over the candidates (champion and no-op apart, a non-finite value is not a
    candidate). Stage 0b (design E1) asks whether the mid-era sd of the fresh set is at least 1.5 times the sd of the T-509 pool: this is the line it is read from."""
    import statistics
    parts = []
    for e in ERAS:
        v = [x[e]["yearly"] for nm, x in table.items() if nm not in ("champion", "noop") and e in x and isinstance(x[e].get("yearly"), (int, float))
             and x[e]["yearly"] == x[e]["yearly"] and abs(x[e]["yearly"]) != float("inf")]
        parts.append(("%s n=%d, медиана %.2f, среднее %.2f, sd %.2f" % (e, len(v), statistics.median(v), statistics.fmean(v), statistics.stdev(v))) if len(v) >= 2 else "%s n=%d" % (e, len(v)))
    return "  РАЗБРОС НАБОРА (без чемпиона, годовое отношение): " + "; ".join(parts)


def report(symbols: list, log=print, source: str = "pool") -> str:
    fresh = source == "fresh"
    L = [("T-528 ПЕРЕНОС РАНГА КОНФИГОВ МЕЖДУ ЭПОХАМИ НА СВЕЖЕМ ШИРОКОМ СЛУЧАЙНОМ НАБОРЕ (этап 0б кампании на всей истории; rank_signal: разрешено только при rho > 0.4 И drift/spread < 1.0)" if fresh else
          "T-509 ПЕРЕНОС РАНГА КОНФИГОВ МЕЖДУ ЭПОХАМИ (предпроверка перед поиском новых чемпионов; rank_signal: разрешено только при rho > 0.4 И drift/spread < 1.0)"),
         "ПРОИСХОЖДЕНИЕ: scripts/t509_rank_transfer.py --report%s, %s; прогоны logs/t485_hist/pool (early и mid, Dukascopy, чистый старт), карточки фермы %s (ours); "
         "метрика одна на все эпохи: годовой доход ликвидации на пол копилки" % (" --source fresh" if fresh else "", time.strftime("%Y-%m-%d %H:%M"),
                                                                              "run_catalog/T528_FRESH" if fresh else "run_catalog/T509_POOL"), ""]
    cells = allowed = 0
    tot = {"z": [0, 0], "nc": [0, 0], "loeo": [0, 0], "gain_pos": [0, 0], "p05": [0, 0]}          # [allowed or hit, counted]
    ceil_tot = {e: [0, 0] for e in ERAS}                                                            # [candidates at the target, candidates]
    long_tot = {"n": 0, "stress_hi": 0, "pooled_lo": 0, "pooled_hi": 0, "champ": []}                # T-530: candidates on the capital of every era
    for sym in symbols:
        try:
            c = _cands(sym, source)
            c["chosen"] = [nm for nm in c["chosen"] if nm != "noop"]
            t = metrics(sym, log) if source == "pool" else metrics(sym, log, source)
        except (OSError, ValueError) as e:
            L += ["%s: нет набора или прогонов (%s)" % (sym, e), ""]
            continue
        L.append("%s: %s. Кандидатов %d, ворота %s" % (sym, c["note"], len(c["chosen"]), "применены" if c["gate_applied"] else ("не применены по замыслу (свежий набор)" if fresh else "НЕ применены")))
        L.append("  %-12s %9s %9s %9s   %s" % ("кандидат", "early", "mid", "ours", "пол early / mid / ours"))
        for nm in c["chosen"]:
            v = t.get(nm, {})
            f = lambda e, k: "-" if e not in v or v[e][k] is None else ("%.2f" % v[e][k] if k == "yearly" else "%.0f" % v[e][k])        # noqa: E731
            L.append("  %-12s %9s %9s %9s   %s / %s / %s" % (nm, f("early", "yearly"), f("mid", "yearly"), f("ours", "yearly"), f("early", "floor"), f("mid", "floor"), f("ours", "floor")))
        if fresh:
            L.append(spread_line(t))
        cl = ceilings(t)
        if cl:
            L.append("  ПОТОЛОК НАБОРА (без чемпиона; цель %.1f): " % TARGET + "; ".join(
                "%s лучший %.2f (не ниже цели %d из %d; чемпион %s)" % (e, cl[e]["best"], cl[e]["at_target"], cl[e]["n"], ("%.2f" % cl[e]["champion"]) if cl[e]["champion"] is not None else "-")
                for e in ERAS if e in cl))
            for e in cl:
                ceil_tot[e][0] += cl[e]["at_target"]
                ceil_tot[e][1] += cl[e]["n"]
        lr = long_run(t)
        if lr:
            lo, hi = LONG_BARS
            fc = lambda x: "-" if x is None else "%.2f" % x                                           # noqa: E731
            L.append("  КАПИТАЛ ВСЕХ ЭПОХ (без чемпиона, кандидатов %d): доход ours в год на наибольший из трёх полов - лучший %.2f (%s), медиана %.2f, не ниже %.1f: %d, чемпион %s; "
                     "доход всех эпох в год на тот же пол - лучший %.2f, медиана %.2f, не ниже %.1f: %d, не ниже %.1f: %d, чемпион %s" % (
                         lr["n"], lr["stress"]["best"], lr["stress"]["best_name"], lr["stress"]["median"], hi, lr["stress"]["at"][hi], fc(lr["stress"]["champion"]),
                         lr["pooled"]["best"], lr["pooled"]["median"], lo, lr["pooled"]["at"][lo], hi, lr["pooled"]["at"][hi], fc(lr["pooled"]["champion"])))
            long_tot["n"] += lr["n"]
            long_tot["stress_hi"] += lr["stress"]["at"][hi]
            long_tot["pooled_lo"] += lr["pooled"]["at"][lo]
            long_tot["pooled_hi"] += lr["pooled"]["at"][hi]
            if lr["pooled"]["champion"] is not None:
                long_tot["champ"].append(lr["pooled"]["champion"])
        for a_era, b_era in DIRECTIONS:
            r = transfer(t, a_era, b_era)
            s = r["signal"]
            cells += 1
            allowed += 1 if s.get("allowed") else 0
            L.append("  %-5s -> %-5s: кандидатов %3d, rho %s, drift/spread %s -> %s%s%s" % (
                a_era, b_era, r["n"], ("%+.2f" % s["rho"]) if "rho" in s else "-", ("%.2f" % s["ratio"]) if s.get("ratio") is not None else "-",
                "РАЗРЕШЕНО" if s.get("allowed") else "запрещено", ("; место чемпиона %d -> %d" % r["champion_rank"]) if "champion_rank" in r else "",
                ("; топ-5 эры А в эре Б: медиана %.2f против медианы всех %.2f (перевес %+.2f, доля случайных пятёрок не хуже %.3f)" % (
                    r["top5"]["median_top5_in_B"], r["top5"]["median_all_in_B"], r["top5"]["gain"], r["top5"]["p"])) if "top5" in r else ""))
            if "top5" in r:
                tot["gain_pos"][0] += 1 if r["top5"]["gain"] > 0 else 0
                tot["gain_pos"][1] += 1
                tot["p05"][0] += 1 if r["top5"]["p"] < 0.05 else 0
                tot["p05"][1] += 1
        L.append("  ЧУВСТВИТЕЛЬНОСТЬ (добавлена 01.10 после первых двух пар, в predict_1001 её нет; первичный вердикт - ворота выше):")
        L.append("    ворота на стандартизованных в эре значениях (сдвиг уровня, общий для всех кандидатов, не считается ценой переноса):")
        for a_era, b_era in DIRECTIONS:
            r = _pair(t, a_era, b_era, standardise=True)
            tot["z"][0] += 1 if r["signal"].get("allowed") else 0
            tot["z"][1] += 1
            L.append("      %-5s -> %-5s: %s" % (a_era, b_era, _fmt(r)))
        L.append("    без чемпиона (его значение на нашей ленте - победитель отбора кампании на ней: сторона, видевшая судью), направления с ours:")
        for a_era, b_era in DIRECTIONS:
            if "ours" not in (a_era, b_era):
                continue
            r = _pair(t, a_era, b_era, drop=("champion",))
            tot["nc"][0] += 1 if r["signal"].get("allowed") else 0
            tot["nc"][1] += 1
            L.append("      %-5s -> %-5s: %s" % (a_era, b_era, _fmt(r)))
        L.append("    отбор по двум другим эпохам на третью (среднее стандартизованных, без чемпиона):")
        for held in ERAS:
            r = loeo(t, held)
            if "signal" not in r:
                L.append("      -> %-5s: кандидатов %d, мало или нулевой разброс" % (held, r["n"]))
                continue
            tot["loeo"][0] += 1 if r["signal"].get("allowed") else 0
            tot["loeo"][1] += 1
            L.append("      -> %-5s: %s" % (held, _fmt(r)))
        L.append("")
    L.append("ИТОГО: направлений с разрешённым рангом %d из %d посчитанных" % (allowed, cells))
    L.append("ПОТОЛКИ НАБОРОВ ИТОГО (кандидатов не ниже цели %.1f, чемпионы не считаются): %s" % (TARGET, ", ".join("%s %d из %d" % (e, ceil_tot[e][0], ceil_tot[e][1]) for e in ERAS)))
    if long_tot["n"]:
        L.append("КАПИТАЛ ВСЕХ ЭПОХ ИТОГО (T-530; кандидатов %d, чемпионы не считаются): доход ours в год на наибольший пол трёх эпох не ниже %.1f у %d; доход всех эпох в год на тот же пол не ниже %.1f у %d, "
                 "не ниже %.1f у %d; чемпионов с доходом всех эпох на пол не ниже %.1f: %d из %d. ДОЛГ T-531: полы эпох - нижняя граница капитала, окна early и mid обходят 2008-2010 и "
                 "2014-12-01..2015-01-20 (день отмены потолка SNB), скан скользящих окон с кризисами ведёт T-531" % (
                     long_tot["n"], LONG_BARS[1], long_tot["stress_hi"], LONG_BARS[0], long_tot["pooled_lo"], LONG_BARS[1], long_tot["pooled_hi"], LONG_BARS[0],
                     sum(1 for x in long_tot["champ"] if x >= LONG_BARS[0]), len(long_tot["champ"])))
    L.append("ЧУВСТВИТЕЛЬНОСТЬ ИТОГО: ворота на стандартизованных значениях %d из %d; без чемпиона (направления с ours) %d из %d; отбор по двум эпохам на третью %d из %d; перевес топ-5 над медианой "
             "положителен в %d из %d направлений первичного счёта, доля случайных пятёрок не хуже меньше 0.05 в %d из %d"
             % (tot["z"][0], tot["z"][1], tot["nc"][0], tot["nc"][1], tot["loeo"][0], tot["loeo"][1], tot["gain_pos"][0], tot["gain_pos"][1], tot["p05"][0], tot["p05"][1]))
    L += ["", "ЧИТАТЬ ТАК: ранжирование разрешено только там, где порядок кандидатов переносится (rho > 0.4) и цена переноса меньше разброса между кандидатами (drift/spread < 1.0). "
              "Где оно запрещено, выход поиска НЕ годится вовсе - ни вершина, ни среднее, остаётся действующий конфиг. Набор без применённых ворот не воспроизводит ранжирование кампании "
              "и называется в строке пары. drift у rank_signal - медиана |b - a| БЕЗ центрирования: общий сдвиг уровня между эпохами (полы Dukascopy в 1.4-15 раз выше нашей ленты) читается как цена переноса "
              "и может запретить ранг, чей ПОРЯДОК переносится; поэтому справочно стандартизованный вариант. Перевес топ-5 - в сырых годовых отношениях; доля случайных пятёрок - точный перебор всех "
              "пятёрок набора (контроль случайного подмножества, без выборки)."]
    return "\n".join(L) + "\n"


def mini(sym: str, log=print) -> int:
    """The judged mini-run: the candidate that equals the champion (a NO-OP patch through the patch path) on the early era must give the champion's own numbers to the unit,
    and the first two real candidates must give DIFFERENT numbers (the patch fired)."""
    import t508_floor_levers as T
    c = load_cands(sym) if os.path.exists(cand_path(sym)) else pick(sym, n=3, sample=12, log=log)
    d0, d1 = T.COMMON_ERA["early"]
    a, b = T._ep(d0), T._ep(d1)
    base = _metric(T._common_view(T._era_pick(T.era_docs(sym, False))["early"], "early"), a, b)
    # the no-op: the champion's first field rewritten with its own value
    from python_bridge.catalog import cardfile
    import t215_realmoney as rm
    champ = dict(cardfile.read_json(str(cardfile.resolve(rm.champion_of(sym)["source"])))["config"])
    key = next(k for k in champ if k not in ("symbol", "spread_pad_pips"))
    c["patch"]["noop"] = {key: champ[key]}
    c["chosen"] = list(dict.fromkeys(list(c["chosen"]) + ["noop"]))
    with io.open(cand_path(sym), "w", encoding="utf-8") as f:
        json.dump(c, f, ensure_ascii=False)
    got = {}
    for nm in ["noop"] + [x for x in c["chosen"] if x not in ("champion", "noop")][:2]:
        run_one(sym, "early", nm, log)
        got[nm] = _metric(_load_gz(run_path(sym, "early", nm)), a, b)
    log("[T-509] МИНИ-ПРОГОН %s early: чемпион доход %.0f пол %.0f" % (sym, base["income"], base["floor"]))
    ok = True
    for nm, m in got.items():
        same = abs(m["income"] - base["income"]) < 0.5 and abs(m["floor"] - base["floor"]) < 0.5
        log("[T-509]   %-10s доход %.0f пол %.0f сделок %d -> %s" % (nm, m["income"], m["floor"], m["trades"], "СОВПАЛ с чемпионом" if same else "отличается"))
        ok = ok and (same if nm == "noop" else not same)
    log("[T-509] приёмка: %s" % ("путь патча верен (пустая правка совпала, настоящие кандидаты отличаются)" if ok else "ПУТЬ ПАТЧА НЕ ВЕРЕН - дальше не идти"))
    return 0 if ok else 4


def self_test() -> int:
    import tempfile
    # the patch: only fields that differ, never the symbol or the pad
    assert patch_of({"a": 1, "b": 2, "symbol": "X", "spread_pad_pips": 0.5, "n": 5}, {"a": 1, "b": 3, "spread_pad_pips": 0.0}) == {"b": 2, "n": 5}
    assert name_of("C:/x/EURCAD_NA_NA_NA_BS_402c713f.json.gz") == "c_402c713f"
    # the farm's job table: the mini-run's "noop" (no padded entry) is never a job (it killed the EURCAD farm dispatch with a KeyError, 01.10)
    assert farm_jobs({"champion_padded": {"p": 0}, "chosen": ["champion", "noop", "c_a"], "padded": {"c_a": {"p": 1}}}) == {"champion": {"p": 0}, "c_a": {"p": 1}}
    # the farm retry: a one-off failure (the report-stamping race) is cured by the second call, a repeating one is returned after 1 + retries calls, the warm-up runs before each retry only
    calls, warms, logged = [], [], []

    def flaky():
        calls.append(1)
        return ({"a": 1}, {"c_x": "Traceback...\nUnverifiedDataError: USDCHF has 7 unresolved holes\n"}) if len(calls) == 1 else ({"c_x": 2}, {})
    r, f = dispatch_retry(flaky, retries=2, log=logged.append, between=lambda: warms.append(1))
    assert len(calls) == 2 and warms == [1] and not f and r == {"a": 1, "c_x": 2} and len(logged) == 1 and "UnverifiedDataError" in logged[0], (calls, warms, f, r, logged)
    calls.clear(), warms.clear(), logged.clear()
    r, f = dispatch_retry(lambda: (calls.append(1) or ({}, {"c_y": "boom\nValueError: real\n"})), retries=2, log=logged.append, between=lambda: warms.append(1))
    assert len(calls) == 3 and len(warms) == 2 and list(f) == ["c_y"] and len(logged) == 3, (calls, warms, f, logged)
    # the metric cache: a cell is computed once per source-file state, a changed file recomputes it, an older cache version is not trusted, the file round-trips
    dq = tempfile.mkdtemp(prefix="t509_")
    src = os.path.join(dq, "run.json.gz")
    with io.open(src, "w", encoding="utf-8") as f:
        f.write("x")
    cells, n, saved = {}, [], []
    one = lambda: (n.append(1) or {"yearly": 0.5, "income": 1.0, "floor": 2.0, "trades": 3})          # noqa: E731
    assert cached_cell(cells, "k", src, one, lambda: saved.append(1))["yearly"] == 0.5 and cached_cell(cells, "k", src, one)["yearly"] == 0.5 and len(n) == 1 and len(saved) == 1
    with io.open(src, "w", encoding="utf-8") as f:
        f.write("xy")                                                                                  # the source changed: computed again
    cached_cell(cells, "k", src, one)
    assert len(n) == 2
    real_store = globals()["STORE"]
    globals()["STORE"] = dq
    try:
        cache_save("TST", cells)
        assert cache_load("TST") == cells and cache_load("NOPE") == {}
        with io.open(cache_path("TST"), "w", encoding="utf-8") as f:
            json.dump({"v": METRIC_V + 1, "cells": cells}, f)
        assert cache_load("TST") == {}
    finally:
        globals()["STORE"] = real_store
    # memory gate: the run starts only with its peak and the reserve free
    assert mem_ok(10000.0, avail_mb=10000.0 + RESERVE_MB) and not mem_ok(10000.0, avail_mb=10000.0 + RESERVE_MB - 1.0)
    # the transfer: a table whose second era is the first plus tiny noise transfers, a shuffled one does not; the champion rank and the top five come out
    tbl = {"champion": {"early": {"yearly": 0.5}, "mid": {"yearly": 0.5}}}
    for i in range(20):
        tbl["c_%d" % i] = {"early": {"yearly": float(i)}, "mid": {"yearly": float(i) + (0.01 if i % 2 else -0.01)}, "ours": {"yearly": float((i * 7) % 20)}}
    r1 = transfer(tbl, "early", "mid")
    assert r1["signal"]["allowed"] and r1["n"] == 21 and r1["champion_rank"][0] == r1["champion_rank"][1] == 20, r1
    assert r1["top5"]["gain"] > 3.0, r1                                              # the top of era A is the top of era B: a big gain over the median
    r2 = transfer(tbl, "early", "ours")
    assert not r2["signal"]["allowed"] and "champion_rank" not in r2, r2            # the champion has no 'ours' value here: not in the pair of eras
    # the readings added on 01.10: per-era standardisation, the exact random-subset control, the champion left out, leave-one-era-out
    assert _z([1.0, 2.0, 3.0, 4.0, 5.0]) is not None and abs(_z([1.0, 2.0, 3.0, 4.0, 5.0])[2]) < 1e-12 and _z([2.0, 2.0, 2.0, 2.0]) is None
    assert abs(perm_p(list(range(20)), [19, 18, 17, 16, 15]) - 136.0 / 15504.0) < 1e-12        # perfect pick: only subsets holding the top three tie it (C(17,2) of C(20,5))
    assert 0.3 < perm_p(list(range(20)), [8, 9, 10, 11, 12]) < 0.7                              # the middle five: about half of random fives are at least as good
    shift = {"champion": {"early": {"yearly": 9.0}, "ours": {"yearly": 9.0}}}
    for i in range(20):
        shift["c_%d" % i] = {"early": {"yearly": 0.01 * i}, "mid": {"yearly": 0.30 + 0.05 * i}, "ours": {"yearly": 0.50 + 0.10 * i}}      # same order, a common shift and a wider scale
    r3 = transfer(shift, "early", "mid")
    assert r3["signal"]["rho"] > 0.99 and not r3["signal"]["allowed"], r3["signal"]                 # uncentred drift refuses an order that transfers perfectly
    r4 = _pair(shift, "early", "mid", standardise=True)
    assert r4["signal"]["allowed"] and r4["n"] == 20, r4                                           # the champion has no mid value: not in the set; the standardised gate lets it through
    r5 = _pair(shift, "early", "ours", drop=("champion",))
    assert r5["n"] == 20 and "champion_rank" not in r5 and _pair(shift, "early", "ours")["n"] == 21
    shift["champion"]["mid"] = {"yearly": -5.0}                                                    # the champion now has all three eras, and wild values: loeo must still leave it out
    r6 = loeo(shift, "ours")
    assert r6["n"] == 20 and r6["signal"]["allowed"] and r6["top5"]["p"] < 0.01 and r6["top5"]["gain"] > 0, r6      # champion out; a perfect pooled order is allowed and beats random fives
    assert loeo({"champion": {"early": {"yearly": 1.0}}}, "mid")["n"] == 0
    # the launcher: runs a pair's todo through a fake starter, workers at a time, memory permitting, logs a failed run, ends
    d = tempfile.mkdtemp(prefix="t509_")
    global STORE
    old, STORE = STORE, d
    try:
        with io.open(cand_path("TST"), "w", encoding="utf-8") as f:
            json.dump({"chosen": ["champion", "c_a", "c_b", "c_c"], "patch": {}}, f)
        started, clock = [], [0]

        class FakeProc:
            def __init__(self, nm):
                self.nm = nm

            def poll(self):
                return 7 if self.nm == "c_b" else 0
        real_run_path = globals()["run_path"]
        globals()["run_path"] = lambda sym, era, nm: os.path.join(d, "none_%s_%s" % (era, nm))
        import t485_reserve as _R
        real_ref = _R.champion_ref
        _R.champion_ref = lambda sym: ("TST_CATALOG", "0123abcd")                    # dw-12 A-F3: the real resolver refuses a symbol the registry does not know
        try:
            rc = run_pair("TST", ["early"], 2, log=lambda m: None, starter=lambda e, nm: (started.append((e, nm)) or FakeProc(nm)), poll=0, sleep=lambda x: None,
                          avail=lambda: 100000.0, expected=lambda s, e: 1000.0)
        finally:
            globals()["run_path"] = real_run_path
            _R.champion_ref = real_ref
        assert sorted(started) == [("early", "c_a"), ("early", "c_b"), ("early", "c_c")] and rc == 3, (started, rc)
        assert not mem_ok(10 ** 9, avail_mb=1000.0)                                     # no memory: the guard says no
        fl = os.path.join(d, "YIELD")
        assert not yielding(fl) and (io.open(fl, "w").close() or True) and yielding(fl) and not yielding(fl, now=time.time() + YIELD_STALE_S + 5.0)   # a fresh flag yields, a stale one does not
    finally:
        STORE = old
    # the pool ceilings: the champion and the no-op stay out, a non-finite value is not a candidate, the target counts at or above, an empty era is left out
    ct = {"champion": {"early": {"yearly": 5.0}}, "noop": {"early": {"yearly": 7.0}}, "c_a": {"early": {"yearly": 0.9}, "mid": {"yearly": 0.1}}, "c_b": {"early": {"yearly": 0.8}},
          "c_c": {"early": {"yearly": 0.1}}, "c_d": {"early": {"yearly": float("nan")}, "mid": {"yearly": float("inf")}}}
    cc = ceilings(ct)
    assert cc["early"]["best"] == 0.9 and cc["early"]["best_name"] == "c_a" and cc["early"]["n"] == 3 and cc["early"]["at_target"] == 2 and cc["early"]["champion"] == 5.0, cc
    assert abs(cc["early"]["median"] - 0.8) < 1e-12 and cc["mid"]["n"] == 1 and cc["mid"]["at_target"] == 0 and "ours" not in cc and cc["mid"]["champion"] is None, cc
    assert ceilings({"champion": {}}) == {}
    # the capital of every era (T-530): stress = ours yearly income / the largest era floor, pooled = all incomes / all years / the same floor; the champion and the no-op stay apart,
    # a NaN, a missing era and a non-positive floor leave a candidate out
    yrs = {"early": 4.0, "mid": 8.0, "ours": 4.0}
    cell = lambda y, i, f: {"yearly": y, "income": i, "floor": f}                                    # noqa: E731
    lt = {"champion": {"early": cell(0.1, 40.0, 100.0), "mid": cell(0.0, 0.0, 200.0), "ours": cell(2.0, 400.0, 100.0)}, "noop": {e: cell(9.0, 9.0, 1.0) for e in ERAS},
          "c_a": {"early": cell(0.1, 40.0, 100.0), "mid": cell(-0.05, -80.0, 200.0), "ours": cell(1.0, 200.0, 50.0)},
          "c_b": {"early": cell(0.2, 80.0, 100.0), "mid": cell(0.1, 160.0, 200.0), "ours": cell(2.0, 400.0, 100.0)},
          "c_nan": {"early": cell(float("nan"), 1.0, 1.0), "mid": cell(0.0, 0.0, 1.0), "ours": cell(0.0, 0.0, 1.0)}, "c_short": {"early": cell(0.1, 1.0, 1.0)},
          "c_zero": {e: cell(0.0, 0.0, 0.0) for e in ERAS}}
    lr = long_run(lt, yrs)
    assert lr["n"] == 2, lr                                      # c_a: stress 1.0 x 50 / 200 = 0.25, pooled 160 / 16 / 200 = 0.05; c_b: stress 1.0, pooled 640 / 16 / 200 = 0.2
    assert abs(lr["stress"]["best"] - 1.0) < 1e-12 and lr["stress"]["best_name"] == "c_b" and abs(lr["stress"]["median"] - 0.625) < 1e-12 and lr["stress"]["champion"] == 1.0, lr
    assert abs(lr["pooled"]["best"] - 0.2) < 1e-12 and abs(lr["pooled"]["median"] - 0.125) < 1e-12 and abs(lr["pooled"]["champion"] - 440.0 / 16 / 200) < 1e-12, lr
    assert lr["stress"]["at"] == {0.2: 2, 0.5: 1} and lr["pooled"]["at"] == {0.2: 1, 0.5: 0}, lr
    assert long_run({"champion": lt["champion"]}, yrs) == {}
    # T-528 stage 0b, the FRESH source. The uniform trial draws what optuna's RandomSampler would: integers inclusive at both ends, floats inside the band, a step on its grid, a choice from the list
    ut = _UniformTrial(random.Random(3))
    ints = {ut.suggest_int("i", 1, 3) for _ in range(300)}
    assert ints == {1, 2, 3} and all(1.0 <= ut.suggest_float("f", 1.0, 2.5) <= 2.5 for _ in range(300)) and {ut.suggest_float("s", 0.0, 0.3, step=0.1) for _ in range(300)} == {0.0, 0.1, 0.2, 0.3}
    assert ut.suggest_categorical("c", ["a", "b"]) in ("a", "b") and ut.suggest_int("one", 4, 4) == 4
    import dataclasses
    from python_bridge.config import SupervisorConfig
    fb = SupervisorConfig(symbol="EURUSD")                                      # a valid baseline: the draw changes the sixteen geometry fields of it and nothing else
    assert not fb.validate()
    a1 = fresh_draw(fb, "EURUSD", 12, 7)
    assert fresh_draw(fb, "EURUSD", 12, 7) == a1, "the same seed must give the same set"
    assert fresh_draw(fb, "EURUSD", 12, 8)["patch"] != a1["patch"] and list(fresh_draw(fb, "GBPCAD", 12, 7)["patch"].values()) != list(a1["patch"].values())
    assert fresh_draw(fb, "EURUSD", 20, 7)["names"][:12] == a1["names"], "N = 12 is the prefix of N = 20"
    assert len(a1["names"]) == len(set(a1["names"])) == len(a1["patch"]) == 12 and all(nm.startswith(FRESH_PREFIX) and not nm.startswith("c_") for nm in a1["names"]), a1["names"]
    assert all(fresh_name("EURUSD", a1["patch"][nm]) == nm for nm in a1["names"]) and a1["tries"] >= 12 and a1["invalid"] >= 0
    fbd = fresh_bounds("EURUSD", fb)
    assert sorted(fbd) == sorted(FRESH_FIELDS) and fbd["take_proffit_base_pips_buy"][0] == FRESH_TP_FLOOR and fbd["grid_step_base_pips_sell"] == (2, 50) and fbd["multi_lots_factor_base_buy"] == (1.0, 2.5), fbd
    for nm in a1["names"]:
        p = a1["patch"][nm]
        assert p and set(p) <= set(FRESH_FIELDS), p                              # only drawn fields move; the pad, the symbol and every frozen field stay out of the patch
        assert all(fbd[f][0] <= v <= fbd[f][1] for f, v in p.items()), p         # inside the declared band (the take from its floor)
        assert p.get("mult_stop_base_buy", 0) <= fb.max_open_orders_base_buy and p.get("mult_stop_base_sell", 0) <= fb.max_open_orders_base_sell, p      # the sampler's coupled cap
        assert not dataclasses.replace(fb, **p).validate(), p
    hi_tp = fresh_draw(fb, "EURUSD", 8, 7, tp_floor=20)["patch"]                # --tp-floor moves the floor of the take band and nothing else
    assert all(v >= 20 for p in hi_tp.values() for f, v in p.items() if f.startswith("take_proffit_base_pips_")) and any(f.startswith("take_proffit_base_pips_") for p in hi_tp.values() for f in p)
    # the document is the shape pick() writes: the farm table, the metrics and the report read it as they read the pool's
    fch = dict(dataclasses.asdict(fb), symbol="EURUSD")
    fdoc = fresh_doc("EURUSD", fch, 0.3, {"champion": "cfg"}, ("CAT", "abcd1234"), 12, 7)
    assert fdoc["chosen"] == ["champion"] + a1["names"] and fdoc["patch"] == a1["patch"] and fdoc["gate_applied"] is False and fdoc["source"] == "fresh" and fdoc["champion_ref"] == {"catalog": "CAT", "run_id": "abcd1234"}
    fj = farm_jobs(fdoc)
    assert list(fj) == ["champion"] + a1["names"] and fj["champion"] == {"champion": "cfg"}, list(fj)
    assert all(fj[nm]["spread_pad_pips"] == 0.3 and "symbol" not in fj[nm] and all(fj[nm][k] == v for k, v in a1["patch"][nm].items()) for nm in a1["names"])
    assert all(fj[nm] == dict({k: v for k, v in fch.items() if k != "symbol"}, spread_pad_pips=0.3, **a1["patch"][nm]) for nm in a1["names"])        # the champion's farm config with the patch, nothing else
    # the source plumbing: the pool's paths and command line are what they were, the fresh source has its own file, cache, catalog and --source flag; an unknown source is refused
    assert os.path.basename(cand_path("X")) == "candidates_X.json" and os.path.basename(cand_path("X", "fresh")) == "fresh_X.json"
    assert os.path.basename(cache_path("X")) == "metrics_X.json" and os.path.basename(cache_path("X", "fresh")) == "metrics_fresh_X.json"
    assert farm_catalog() == FARM_CATALOG and farm_catalog("pool") == FARM_CATALOG and farm_catalog("fresh") == FARM_CATALOG_FRESH != FARM_CATALOG
    assert child_argv("X", "early", "c_a") == [sys.executable, "-u", "-X", "utf8", os.path.abspath(__file__), "--one", "X", "early", "c_a"]
    assert child_argv("X", "early", "f_a", "fresh") == child_argv("X", "early", "f_a") + ["--source", "fresh"]
    for bad_call in (lambda: cand_path("X", "nope"), lambda: cache_path("X", "nope")):
        try:
            bad_call()
        except ValueError:
            continue
        raise AssertionError("an unknown source must be refused")
    # E3 (T-528): the pad-0 world is its own catalog and study; farm_jobs takes the pad off EVERY job (the champion too), changes nothing else and leaves the document alone
    assert farm_catalog("fresh", True) == FARM_CATALOG_FRESH_PAD0 != FARM_CATALOG_FRESH == farm_catalog("fresh", False) and farm_catalog("pool") == FARM_CATALOG
    try:
        farm_catalog("pool", True)
    except ValueError:
        pass
    else:
        raise AssertionError("pad0 without the fresh source must be refused")
    assert len({FARM_STUDY["pool"], FARM_STUDY["fresh"], FARM_STUDY["fresh_pad0"]}) == 3 and FARM_STUDY["fresh_pad0"] == "t528_fresh_pad0"
    fj0 = farm_jobs(fdoc, 0.0)
    assert list(fj0) == list(fj) and all(v["spread_pad_pips"] == 0.0 for v in fj0.values()), fj0
    assert all({k: v for k, v in fj0[nm].items() if k != "spread_pad_pips"} == {k: v for k, v in fj[nm].items() if k != "spread_pad_pips"} for nm in fj)
    assert farm_jobs(fdoc) == fj and fdoc["padded"][a1["names"][0]]["spread_pad_pips"] == 0.3        # the default call is as it was, the document is not mutated
    # the E3 judge on stub worlds: the same order with a constant cost -> rho 1; a reversed order -> rho -1 and F6 material; half a world missing -> the common part, under 4 -> not judged
    d3 = tempfile.mkdtemp(prefix="t509_")
    old3, STORE = STORE, d3
    try:
        enm = ["f_%d" % i for i in range(8)]
        with io.open(cand_path("TST", "fresh"), "w", encoding="utf-8") as f:
            json.dump({"chosen": ["champion"] + enm, "patch": {}, "note": "t", "gate_applied": False,
                       "padded": {n: {"take_proffit_base_pips_buy": 10, "take_proffit_base_pips_sell": (3 if i < 5 else 10)} for i, n in enumerate(enm)}}, f)
        py = {n: float(i) for i, n in enumerate(enm)}
        world = lambda zero: (lambda s, names, cat: dict(py) if cat == farm_catalog("fresh") else dict(zero))                # noqa: E731
        r1 = e3_padworld("TST", reader=world({n: py[n] + 0.5 for n in enm}))
        assert r1["n"] == 8 and abs(r1["rho"] - 1.0) < 1e-12 and r1["lower"] == 8 and r1["missing"] == 0 and r1["tp_low_n"] == 5 and abs(r1["tp_low_rho"] - 1.0) < 1e-12, r1
        assert abs(r1["med_pad"] - 3.5) < 1e-12 and abs(r1["med_zero"] - 4.0) < 1e-12, r1
        t1 = render_e3(r1)
        assert "СБЫЛОСЬ" in t1 and "rho 1.00 на 5" in t1 and "у 8 из 8" in t1, t1
        r2 = e3_padworld("TST", reader=world({n: float(7 - i) for i, n in enumerate(enm)}))
        assert r2["rho"] < -0.99 and r2["lower"] == 4 and "F6 СУЩЕСТВЕННА" in render_e3(r2), r2
        mid = e3_padworld("TST", reader=world({n: v for n, v in zip(enm, (2.0, 1.0, 0.0, 4.0, 3.0, 5.0, 7.0, 6.0))}))
        assert 0.8 <= mid["rho"] < 0.9 and "ПРОМАХ ВНИЗ, но F6 не существенна" in render_e3(mid), mid
        weak = e3_padworld("TST", reader=world({n: v for n, v in zip(enm, (3.0, 0.0, 2.0, 1.0, 7.0, 4.0, 6.0, 5.0))}))
        assert 0.0 < weak["rho"] < 0.8 and "F6 СУЩЕСТВЕННА" in render_e3(weak), weak                                       # a weak positive rho is below the kill line too
        r3 = e3_padworld("TST", reader=world({n: py[n] for n in enm[:3]}))
        assert r3["n"] == 3 and r3["rho"] is None and r3["missing"] == 5 and "НЕ СУДИТСЯ" in render_e3(r3), r3
        with io.open(cand_path("TST", "fresh"), "w", encoding="utf-8") as f:                                              # a set whose takes all start at 5: the TP < 5 half is not checkable
            json.dump({"chosen": ["champion"] + enm, "patch": {}, "note": "t", "gate_applied": False,
                       "padded": {n: {"take_proffit_base_pips_buy": 10, "take_proffit_base_pips_sell": 5} for n in enm}}, f)
        r4 = e3_padworld("TST", reader=world({n: py[n] + 0.5 for n in enm}))
        assert r4["tp_low_n"] == 0 and r4["tp_low_rho"] is None and "НЕ ПРОВЕРЯЕМО" in render_e3(r4), r4
        with io.open(cand_path("TST", "fresh"), "w", encoding="utf-8") as f:                                              # three low takes are too few for a rank correlation
            json.dump({"chosen": ["champion"] + enm, "patch": {}, "note": "t", "gate_applied": False,
                       "padded": {n: {"take_proffit_base_pips_buy": 10, "take_proffit_base_pips_sell": (4 if i < 3 else 10)} for i, n in enumerate(enm)}}, f)
        r5 = e3_padworld("TST", reader=world({n: py[n] + 0.5 for n in enm}))
        assert r5["tp_low_n"] == 3 and r5["tp_low_rho"] is None and "НЕ ПРОВЕРЯЕМО: 3 конфигов" in render_e3(r5), r5
    finally:
        STORE = old3
    # the report renders on a synthetic candidate file (no runs): it says so instead of inventing numbers
    d2 = tempfile.mkdtemp(prefix="t509_")
    STORE = d2
    try:
        with io.open(cand_path("TST"), "w", encoding="utf-8") as f:
            json.dump({"chosen": ["champion"], "patch": {}, "note": "тест", "gate_applied": False}, f)
        real_metrics, real_strftime = metrics, time.strftime
        globals()["metrics"] = lambda sym, log=print: {"champion": {}}
        time.strftime = lambda fmt: "2026-10-04 00:00"
        try:
            txt = report(["TST"])
        finally:
            globals()["metrics"] = real_metrics
            time.strftime = real_strftime
        assert "ИТОГО: направлений с разрешённым рангом 0 из 6" in txt and "кандидатов   0" in txt, txt
        # the pool's report is the report of git HEAD 4da67e4b word for word: the header, the provenance line and the gate sentence are the lines the fresh source had to branch around
        assert txt.splitlines()[:4] == [
            "T-509 ПЕРЕНОС РАНГА КОНФИГОВ МЕЖДУ ЭПОХАМИ (предпроверка перед поиском новых чемпионов; rank_signal: разрешено только при rho > 0.4 И drift/spread < 1.0)",
            "ПРОИСХОЖДЕНИЕ: scripts/t509_rank_transfer.py --report, 2026-10-04 00:00; прогоны logs/t485_hist/pool (early и mid, Dukascopy, чистый старт), карточки фермы run_catalog/T509_POOL (ours); "
            "метрика одна на все эпохи: годовой доход ликвидации на пол копилки", "", "TST: тест. Кандидатов 1, ворота НЕ применены"], txt
        assert "РАЗБРОС НАБОРА" not in txt and "T-528" not in txt
        # the fresh report reads the fresh file, the fresh metrics and says what the set is; the spread line carries n, median, mean, sd
        with io.open(cand_path("TST", "fresh"), "w", encoding="utf-8") as f:
            json.dump({"chosen": ["champion", "f_a", "f_b", "f_c"], "patch": {}, "note": "свежий тест", "gate_applied": False}, f)
        seen = []
        cl_ = lambda y: {"yearly": y, "income": 10.0 * y, "floor": 100.0, "trades": 5}                    # noqa: E731
        real_metrics = metrics
        globals()["metrics"] = lambda sym, log=print, source="pool": (seen.append(source) or {"champion": {"early": cl_(9.0)}, "f_a": {"early": cl_(1.0), "mid": cl_(0.0)},
                                                                                              "f_b": {"early": cl_(2.0), "mid": cl_(1.0)}, "f_c": {"early": cl_(4.0)}})
        try:
            ftxt = report(["TST"], source="fresh")
        finally:
            globals()["metrics"] = real_metrics
        assert seen == ["fresh"] and "T-528 ПЕРЕНОС РАНГА" in ftxt and "--report --source fresh, " in ftxt and "run_catalog/T528_FRESH" in ftxt and "свежий тест" in ftxt and "не применены по замыслу" in ftxt, ftxt
        assert "РАЗБРОС НАБОРА (без чемпиона, годовое отношение): early n=3, медиана 2.00, среднее 2.33, sd 1.53; mid n=2, медиана 0.50, среднее 0.50, sd 0.71; ours n=0" in ftxt, ftxt
    finally:
        STORE = old
    # the spread line leaves the champion, the no-op and every non-finite value out, and says n only for an era with fewer than two candidates
    sl = spread_line({"champion": {"early": {"yearly": 99.0}}, "noop": {"early": {"yearly": 98.0}}, "a": {"early": {"yearly": 1.0}}, "b": {"early": {"yearly": 3.0}},
                      "n": {"early": {"yearly": float("nan")}}, "i": {"early": {"yearly": float("inf")}}, "m": {"mid": {"yearly": 5.0}}})
    assert sl.endswith("early n=2, медиана 2.00, среднее 2.00, sd 1.41; mid n=1; ours n=0"), sl
    print("t509_rank_transfer self-test: OK")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[1])
    ap.add_argument("--candidates", metavar="SYM")
    ap.add_argument("--n", type=int, default=None, help="candidates a pair, the champion apart (pool: 30; fresh: %d)" % FRESH_N)
    ap.add_argument("--sample", type=int, default=120)
    ap.add_argument("--one", nargs=3, metavar=("SYM", "ERA", "NAME"))
    ap.add_argument("--run", metavar="SYM")
    ap.add_argument("--eras", default="early,mid")
    ap.add_argument("--workers", type=int, default=2)
    ap.add_argument("--farm", metavar="SYM")
    ap.add_argument("--report", default="")
    ap.add_argument("--write", default="")
    ap.add_argument("--mini", metavar="SYM")
    ap.add_argument("--source", choices=SOURCES, default="pool",
                    help="candidate source: pool = the passport campaign's pool (T-509, default); fresh = a fresh wide random draw, no gate (T-528 stage 0b, see the module doc)")
    ap.add_argument("--seed", type=int, default=None, help="--candidates --source fresh: the draw's seed (default %d)" % FRESH_SEED)
    ap.add_argument("--tp-floor", type=int, default=FRESH_TP_FLOOR, help="--candidates --source fresh: the lowest take_proffit_base_pips drawn (default %d)" % FRESH_TP_FLOOR)
    ap.add_argument("--pad0", action="store_true", help="--farm --source fresh only (E3 of T-528): the same candidates on our tape with the book pad taken off, in run_catalog/T528_FRESH_PAD0")
    ap.add_argument("--e3", metavar="SYM", help="E3 of T-528: the fresh candidates of the pair on our tape, book pad against pad 0 (needs both farm runs): Spearman rho and the prediction")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()
    fresh = a.source == "fresh"
    kw = {"source": a.source} if fresh else {}                  # the pool is called exactly as before the fresh source existed
    if a.seed is not None and not fresh:
        ap.error("--seed belongs to --source fresh (the pool's draw is the fixed T-509 seed %d)" % SEED)
    if a.mini and fresh:
        ap.error("--mini judges the pool's patch path; the fresh candidates go through the same run_one/run_history path")
    if a.pad0 and not (a.farm and fresh):
        ap.error("--pad0 belongs to --farm --source fresh (E3 of T-528)")
    if a.e3 and not fresh:
        ap.error("--e3 belongs to --source fresh (E3 of T-528)")
    if a.pad0:
        kw["pad0"] = True
    if a.e3:
        # the provenance line goes first: a report that FINDINGS cites without one stops the commit (scripts/provenance_gate.py, "ПРОИСХОЖДЕНИЕ" in the first 8 lines)
        text = ("ПРОИСХОЖДЕНИЕ: scripts/t509_rank_transfer.py --e3 --source fresh, %s; карточки фермы run_catalog/T528_FRESH и run_catalog/T528_FRESH_PAD0 (наша лента %s..%s, паспорт чемпиона robo); "
                "метрика: годовой доход ликвидации на пол копилки\n" % (time.strftime("%Y-%m-%d %H:%M"), OURS[0], OURS[1])) + render_e3(e3_padworld(a.e3.upper()))
        print(text)
        if a.write:
            with io.open(a.write, "w", encoding="utf-8", newline="\n") as f:
                f.write(text + "\n")
        return 0
    if a.candidates:
        if fresh:
            fresh_pick(a.candidates.upper(), a.n if a.n is not None else FRESH_N, a.seed if a.seed is not None else FRESH_SEED, a.tp_floor)
        else:
            pick(a.candidates.upper(), a.n if a.n is not None else 30, a.sample)
        return 0
    if a.one:
        run_one(a.one[0].upper(), a.one[1], a.one[2], **kw)
        return 0
    if a.run:
        return run_pair(a.run.upper(), [e.strip() for e in a.eras.split(",") if e.strip()], a.workers, **kw)
    if a.farm:
        return farm_ours(a.farm.upper(), **kw)
    if a.mini:
        return mini(a.mini.upper())
    if a.report:
        text = report([x.strip().upper() for x in a.report.split(",") if x.strip()], **kw)
        print(text)
        if a.write:
            with io.open(a.write, "w", encoding="utf-8", newline="\n") as f:
                f.write(text)
        return 0
    ap.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
