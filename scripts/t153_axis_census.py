#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""T-153: census of search axes that never rotated - the blind-zone map.

WHY. The EA carries ~268 inputs, config.TUNABLE_FIELDS exposes 182 of them,
and a real campaign varies 2-4. Which axes were NEVER varied in ANY campaign
was folklore, not a measured fact - so A/B candidates were picked from memory.
This instrument reads the whole run_catalog corpus and answers it with numbers.

WHAT IT MEASURES, EXACTLY. For every field of TUNABLE_FIELDS: how many
DISTINCT values it takes across the sampled corpus, in how many catalogs it
was present at all, and in how many of them it took more than one value
inside that single catalog. An axis is called "never rotated" when the whole
corpus holds FEWER THAN 3 distinct values for it.

WHAT IT DOES NOT MEASURE. Absence from a card is not the same as constancy:
some catalogs store a 68-key projection of the config instead of the full
186-key dump, so an axis missing there is unobserved, not fixed. The report
separates the two ("нет в карточках" vs "константа") and prints how many
cards actually carried each axis - read that column before believing a row.
Nor does a rotated axis mean it was rotated WELL: three values across four
years of campaigns is technically "rotated" and practically still blind.

Zero runs: the instrument only reads cards.

    python -X utf8 scripts/t153_axis_census.py
    python -X utf8 scripts/t153_axis_census.py --limit 200 --json out.json
    python -X utf8 scripts/t153_axis_census.py --axis grid_level3_base_buy
    python -X utf8 scripts/t153_axis_census.py --self-test
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from concurrent.futures import ThreadPoolExecutor

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from python_bridge.config import TUNABLE_FIELDS  # noqa: E402

#: an axis with fewer than this many distinct values in the WHOLE corpus
#: never rotated. 3 (not 2) on purpose: a two-value axis is an on/off flip
#: someone did once, not a searched dimension.
ROTATED_MIN_DISTINCT = 3

#: cards read per catalog directory. The cap is what makes the census cheap
#: (the corpus is ~79k cards / ~35 GB); the sample is spread evenly over the
#: sorted file list, not taken off the head, so an alphabetically clustered
#: sweep cannot masquerade as the whole catalog.
DEFAULT_LIMIT = 200

#: how far into a card we look for its "config" object. Cards put config
#: near the head and the multi-MB test_runs after it, so the scan normally
#: stops within a few KB; this bound only guards a pathological layout.
MAX_SCAN_BYTES = 8_000_000

#: card reads run on a small thread pool - the cost here is per-file latency,
#: not bandwidth (32 KB off the head of each card), and threads release the
#: GIL inside read(). Measured on a cold catalog of ~170 cards: 3.3 s serial
#: against 0.5 s with 8 threads. This is NOT the parquet case where six
#: workers queued behind one disk - there each worker wanted hundreds of MB.
DEFAULT_WORKERS = 8

# --- families -------------------------------------------------------------
# First match wins. The order matters: a tier-2/3 field is reported as a TIER
# field even when its name also says "take" or "grid", because the third tier
# is itself the suspected blind zone (T-049) and splitting it across three
# families would hide exactly the thing we are counting.
FAMILY_RULES = (
    ("гарды",        ("guard_",)),
    ("расписания",   ("intraday_", "trade_start_", "trade_end_",
                      "close_all_orders_daily_", "vol_stop_trade_timing",
                      "min_time_step")),
    ("гэп-лестница", ("gap_",)),
    ("ярусы",        ("level2", "level3", "mult4", "grid_level_base")),
    ("тейк",         ("take_prof", "tp_type")),
    ("шаг",          ("grid_",)),
    ("мульт",        ("mult", "lots", "currency_for_min_lot", "max_lot")),
    ("режим/вход",   ("adx", "probe", "candles_for_open", "revers_signal",
                      "vol_candle")),
)
FAMILY_ORDER = [name for name, _ in FAMILY_RULES] + ["прочее"]

#: axes already measured dead - FINDINGS_TAXONOMY.md section 1 (ТУПИКИ),
#: row numbers in the value. A blind zone that is also a dead end must not be
#: proposed as an A/B candidate, so the report marks it in place instead of
#: leaving the reader to remember.
DEAD_END_AXES = {
    "use_adx_gate": "тупик 36/10: ADX-гейт, знак зависит от копилки",
    "adx_trend_threshold": "тупик 10: ADX как признак висяка AUC 0.476",
    "adx_release_threshold": "тупик 10: ADX как признак висяка AUC 0.476",
    "max_lot_base_buy": "тупик 27: max_lot при лоте 0.01 - 3 потолка",
    "max_lot_base_sell": "тупик 27: max_lot при лоте 0.01 - 3 потолка",
    "multi_lots_factor_base_buy": "тупик 26: мульт при капе - ось мертва",
    "multi_lots_factor_base_sell": "тупик 26: мульт при капе - ось мертва",
}
#: axes that DID move in real experiments but through `--arms field:value`
#: sweeps, whose drivers write a runs.json of RESULT rows (key "arm") and no
#: config at all - so a card census cannot see them by construction. The
#: absence of these from the corpus is an artefact of the instrument, not a
#: measurement, and the report says so on the row itself.
ARM_SWEEP_AXES = {
    "guard_close_all_by_drawdown_money":
        "двигалась плечом: t101_guard_sweep.py:46 (700/350/150), "
        "тупик 22 - на FX не бьёт k13",
    "take_proffit_level3_base_buy": "двигалась плечом: t131_noloss_sweep.py:71",
    "take_proffit_level3_base_sell": "двигалась плечом: t131_noloss_sweep.py:71",
    "take_proffit_level1_corr_base_buy": "двигалась плечом: t133_corr_sweep.py:69",
    "take_proffit_level1_corr_base_sell": "двигалась плечом: t133_corr_sweep.py:69",
}

for _n in range(1, 11):
    for _fam in ("intraday_first_order", "intraday_stop_trade"):
        for _sfx in ("start_hour", "start_minute", "end_hour", "end_minute"):
            DEAD_END_AXES[f"{_fam}_window{_n}_{_sfx}"] = (
                "тупик 23: час входа не механизм")


def family_of(field: str) -> str:
    """Family label for one TUNABLE_FIELDS name (first matching rule)."""
    for name, marks in FAMILY_RULES:
        for m in marks:
            if field.startswith(m) or m in field:
                return name
    return "прочее"


# --- reading cards cheaply ------------------------------------------------

def _match_object(buf: bytes) -> int | None:
    """End offset (exclusive) of the JSON object starting at buf[0], or None
    if buf does not yet contain the whole object."""
    depth = 0
    in_str = False
    esc = False
    for i, ch in enumerate(buf):
        if in_str:
            if esc:
                esc = False
            elif ch == 0x5C:      # backslash
                esc = True
            elif ch == 0x22:      # closing quote
                in_str = False
            continue
        if ch == 0x22:
            in_str = True
        elif ch == 0x7B:          # {
            depth += 1
        elif ch == 0x7D:          # }
            depth -= 1
            if depth == 0:
                return i + 1
    return None


def read_config(path: str, max_scan: int = MAX_SCAN_BYTES) -> dict | None:
    """The card's "config" object, parsed without reading the whole file.

    Cards are up to hundreds of MB (test_runs carries every cycle); config
    sits before it, so we stream until the object closes and stop. Returns
    None when the file has no config object within max_scan bytes - the
    caller counts those, they are never silently dropped.
    """
    needle = b'"config"'
    try:
        fh = open(path, "rb")
    except OSError:
        return None
    with fh:
        buf = b""
        started = False
        read = 0
        while True:
            chunk = fh.read(32768)
            if not chunk:
                return None
            read += len(chunk)
            buf += chunk
            if not started:
                i = buf.find(needle)
                if i >= 0:
                    j = i + len(needle)
                    # only whitespace and one colon may sit before the "{",
                    # otherwise this "config" is a string/null, not an object
                    tail = buf[j:j + 32]
                    k = 0
                    seen_colon = False
                    while k < len(tail) and tail[k:k + 1] in b" \t\r\n:":
                        if tail[k:k + 1] == b":":
                            if seen_colon:
                                break
                            seen_colon = True
                        k += 1
                    if seen_colon and tail[k:k + 1] == b"{":
                        buf = buf[j + k:]
                        started = True
                    else:
                        buf = buf[j:]
                        continue
                else:
                    buf = buf[-len(needle):]
            if started:
                end = _match_object(buf)
                if end is not None:
                    try:
                        return json.loads(buf[:end].decode("utf-8", "replace"))
                    except ValueError:
                        return None
            if read > max_scan:
                return None


def looks_like_arm_results(path: str) -> bool:
    """True for an --arms sweep's runs.json: a list of RESULT rows keyed by
    "arm", carrying no config. Those experiments DID move axes; the census
    cannot see which, and must not report their silence as constancy."""
    try:
        with open(path, "rb") as fh:
            head = fh.read(4096)
    except OSError:
        return False
    return head.lstrip()[:1] == b"[" and b'"arm"' in head


def card_files(dirpath: str, names: list[str]) -> list[str]:
    """Card candidates in one directory: *.json, no leading "_", no manifest."""
    return sorted(n for n in names
                  if n.endswith(".json")
                  and not n.startswith("_")
                  and n != "manifest.json")


def spread_sample(items: list, limit: int) -> list:
    """Up to `limit` items spread evenly over the list (deterministic)."""
    if limit <= 0 or len(items) <= limit:
        return list(items)
    step = len(items) / float(limit)
    return [items[int(i * step)] for i in range(limit)]


def value_key(v):
    """Canonical identity of a config value - 3 and 3.0 are ONE value, True
    and 1 are not (a flag flipped is not a number changed)."""
    if isinstance(v, bool):
        return ("b", v)
    if isinstance(v, (int, float)):
        return ("n", float(v))
    if v is None:
        return ("null", None)
    return ("j", json.dumps(v, sort_keys=True, ensure_ascii=False))


def fmt_value(key) -> str:
    """Short ASCII-safe rendering of a canonical value key."""
    kind, v = key
    if kind == "b":
        return "true" if v else "false"
    if kind == "n":
        if v == int(v) and abs(v) < 1e15:
            return str(int(v))
        return f"{v:g}"
    if kind == "null":
        return "null"
    return str(v)[:24]


# --- the census -----------------------------------------------------------

class Census:
    """Distinct-value tally of every TUNABLE_FIELDS axis over a card corpus."""

    def __init__(self, fields=TUNABLE_FIELDS, track: str | None = None):
        self.fields = list(fields)
        #: optional drilldown - {catalog: {values}} for ONE axis, so "which
        #: campaigns actually moved it" is answered by the tool instead of by
        #: hand (the census alone says how many, never which)
        self.track = track
        self.track_dirs: dict[str, set] = {}
        self.values = {f: set() for f in self.fields}
        self.cards_with = {f: 0 for f in self.fields}
        self.dirs_present = {f: 0 for f in self.fields}
        self.dirs_varied = {f: 0 for f in self.fields}
        self.n_dirs = 0
        self.n_cards = 0
        self.n_unreadable = 0
        self.unreadable_dirs = {}
        self.arm_dirs = []

    def add_dir(self, label: str, configs: list[dict]) -> None:
        """Fold one catalog's sampled configs into the tally."""
        if not configs:
            return
        self.n_dirs += 1
        self.n_cards += len(configs)
        local = {}
        for cfg in configs:
            for f in self.fields:
                if f not in cfg:
                    continue
                k = value_key(cfg[f])
                self.values[f].add(k)
                self.cards_with[f] += 1
                local.setdefault(f, set()).add(k)
        for f, seen in local.items():
            self.dirs_present[f] += 1
            if len(seen) > 1:
                self.dirs_varied[f] += 1
        if self.track and self.track in local:
            self.track_dirs[label] = local[self.track]

    def n_distinct(self, f: str) -> int:
        return len(self.values[f])

    def rotated(self, f: str) -> bool:
        return self.n_distinct(f) >= ROTATED_MIN_DISTINCT

    def status(self, f: str) -> str:
        n = self.n_distinct(f)
        if n == 0:
            return "нет в карточках"
        if n == 1:
            return "константа"
        if n == 2:
            return "2 значения"
        return "вращалась"


def scan(root: str, limit: int, progress: bool = True,
         workers: int = DEFAULT_WORKERS, track: str | None = None) -> Census:
    """Walk run_catalog and build the census. Every directory that DIRECTLY
    holds cards is one catalog unit - the fold subdirectories of a WF
    campaign are counted separately, otherwise a 10-fold campaign would spend
    the whole 200-card budget on fold0."""
    c = Census(track=track)
    t0 = time.time()
    units = []
    for dirpath, _sub, names in os.walk(root):
        cards = card_files(dirpath, names)
        if cards:
            units.append((dirpath, cards))
    units.sort()
    pool = ThreadPoolExecutor(workers) if workers > 1 else None
    for idx, (dirpath, cards) in enumerate(units, 1):
        picked = [os.path.join(dirpath, nm)
                  for nm in spread_sample(cards, limit)]
        raw = (list(pool.map(read_config, picked)) if pool
               else [read_config(p) for p in picked])
        configs = []
        bad = 0
        for path, cfg in zip(picked, raw):
            if isinstance(cfg, dict) and cfg:
                configs.append(cfg)
                continue
            bad += 1
            if looks_like_arm_results(path):
                c.arm_dirs.append(os.path.relpath(path, root))
        if bad:
            c.n_unreadable += bad
            c.unreadable_dirs[os.path.relpath(dirpath, root)] = bad
        c.add_dir(os.path.relpath(dirpath, root), configs)
        if progress and (idx % 50 == 0 or idx == len(units)):
            print(f"  ... {idx}/{len(units)} каталогов, {c.n_cards} карточек, "
                  f"{time.time() - t0:.0f} c", flush=True)
    if pool is not None:
        pool.shutdown()
    return c


# --- report ---------------------------------------------------------------

def _row(c: Census, f: str) -> str:
    vals = sorted(c.values[f], key=lambda k: (k[0], k[1] if k[0] == "n" else 0,
                                              str(k[1])))
    ex = ", ".join(fmt_value(v) for v in vals[:4])
    if len(vals) > 4:
        ex += ", ..."
    if not ex:
        ex = "-"
    return (f"  {f:<46} {c.n_distinct(f):>5} {c.dirs_present[f]:>7} "
            f"{c.dirs_varied[f]:>7} {c.cards_with[f]:>8}  {ex}")


def report(c: Census, root: str, limit: int) -> None:
    print()
    print("=" * 100)
    print("T-153 ПЕРЕПИСЬ ОСЕЙ: что за всю историю кампаний ни разу не вращалось")
    print("=" * 100)
    print(f"корпус: {root}, каталогов с карточками {c.n_dirs}, "
          f"карточек прочитано {c.n_cards} (потолок выборки {limit} на каталог)")
    print(f"осей TUNABLE_FIELDS: {len(c.fields)}; JSON-файлов без config "
          f"(состояния кампаний, сводки) или нечитаемых: {c.n_unreadable}")
    print(f"ось считается вращавшейся при >= {ROTATED_MIN_DISTINCT} различных "
          f"значениях во ВСЁМ корпусе")
    print()
    print("  ВНИМАНИЕ 1: «нет в карточках» - это НЕ измерение константы. "
          "Часть каталогов")
    print("  хранит урезанную проекцию config (68 ключей вместо 186); в них "
          "ось просто")
    print("  не записана. Колонка «карточек» показывает, на скольких "
          "карточках ось видна.")
    print()
    print("  ВНИМАНИЕ 2: плечевые свипы (--arms поле:значение) пишут runs.json "
          "из строк-")
    print("  РЕЗУЛЬТАТОВ с ключом arm и БЕЗ config; диспетчерские кампании "
          "(study.dispatch_")
    print("  configs) - файлы-задания с payload и тоже без config. Такие "
          "прогоны перепись")
    print("  не видит ПО ПОСТРОЕНИЮ; известные оси помечены в итоговой "
          "таблице.")

    by_family = {name: [] for name in FAMILY_ORDER}
    for f in c.fields:
        by_family[family_of(f)].append(f)

    hdr = (f"  {'ось':<46} {'знач':>5} {'катал':>7} {'варьир':>7} "
           f"{'карточек':>8}  примеры")
    for fam in FAMILY_ORDER:
        fields = by_family[fam]
        if not fields:
            continue
        blind = [f for f in fields if not c.rotated(f)]
        print()
        print(f"--- семейство: {fam} "
              f"({len(fields)} осей, невращавшихся {len(blind)}) ---")
        print(hdr)
        for f in sorted(fields, key=lambda x: (-c.n_distinct(x), x)):
            print(_row(c, f))

    blind_all = [f for f in c.fields if not c.rotated(f)]
    print()
    print("=" * 100)
    print(f"ИТОГ: СЛЕПЫЕ ЗОНЫ - {len(blind_all)} осей из {len(c.fields)} "
          f"имеют < {ROTATED_MIN_DISTINCT} различных значений во всём корпусе")
    print("=" * 100)
    for fam in FAMILY_ORDER:
        fields = [f for f in by_family[fam] if not c.rotated(f)]
        if not fields:
            continue
        print()
        print(f"[{fam}] невращавшихся {len(fields)}:")
        for f in sorted(fields, key=lambda x: (-c.cards_with[x], x)):
            note = DEAD_END_AXES.get(f) or ARM_SWEEP_AXES.get(f)
            mark = f"   << {note}" if note else ""
            vals = sorted(c.values[f], key=lambda k: str(k[1]))
            ex = ", ".join(fmt_value(v) for v in vals) or "-"
            print(f"  {f:<46} {c.status(f):<16} знач: {ex:<20} "
                  f"карточек {c.cards_with[f]}, каталогов {c.dirs_present[f]}"
                  f"{mark}")

    n_dead = sum(1 for f in blind_all if f in DEAD_END_AXES)
    n_absent = sum(1 for f in blind_all if c.n_distinct(f) == 0)
    n_const = sum(1 for f in blind_all if c.n_distinct(f) == 1)
    n_two = sum(1 for f in blind_all if c.n_distinct(f) == 2)
    print()
    print(f"разбивка слепых зон: нет в карточках {n_absent}, константа "
          f"{n_const}, 2 значения {n_two}; из них уже измеренные тупики "
          f"{n_dead} (в кандидаты не идут)")
    rot = len(c.fields) - len(blind_all)
    print(f"вращавшихся осей {rot} из {len(c.fields)} "
          f"({100.0 * rot / len(c.fields):.1f}%)")
    n_arm = sum(1 for f in blind_all if f in ARM_SWEEP_AXES)
    if n_arm:
        print(f"из слепых зон {n_arm} двигались плечевыми свипами - их "
              f"молчание в корпусе это дефект прибора, а не факт")
    if c.arm_dirs:
        print(f"файлов-результатов плечевых свипов (runs.json с ключом arm, "
              f"config не пишется): {len(c.arm_dirs)}, например "
              + "; ".join(c.arm_dirs[:3]))
    if c.unreadable_dirs:
        worst = sorted(c.unreadable_dirs.items(), key=lambda kv: -kv[1])[:5]
        print("каталоги с JSON без config (топ-5): "
              + "; ".join(f"{k} - {v}" for k, v in worst))


def report_axis(c: Census, field: str) -> None:
    """Drilldown for one axis: WHICH catalogs moved it, and to what."""
    print()
    print("=" * 100)
    print(f"ОСЬ {field}: {c.n_distinct(field)} различных значений, "
          f"каталогов с записью {c.dirs_present[field]}, "
          f"варьировали {c.dirs_varied[field]}")
    print("=" * 100)
    varied = {d: v for d, v in c.track_dirs.items() if len(v) > 1}
    if not varied:
        print("  ни один каталог не менял эту ось внутри себя")
    for d, vals in sorted(varied.items(), key=lambda kv: -len(kv[1])):
        ex = ", ".join(fmt_value(v) for v in
                       sorted(vals, key=lambda k: str(k[1]))[:8])
        print(f"  {d:<52} {len(vals):>4} знач: {ex}")
    fixed = len(c.track_dirs) - len(varied)
    print(f"  ещё {fixed} каталогов держали ось фиксированной")


def dump_json(c: Census, path: str) -> None:
    out = {
        "n_dirs": c.n_dirs, "n_cards": c.n_cards,
        "rotated_min_distinct": ROTATED_MIN_DISTINCT,
        "axes": {
            f: {
                "family": family_of(f),
                "n_distinct": c.n_distinct(f),
                "dirs_present": c.dirs_present[f],
                "dirs_varied": c.dirs_varied[f],
                "cards_with": c.cards_with[f],
                "status": c.status(f),
                "dead_end": DEAD_END_AXES.get(f),
                "values": [fmt_value(v) for v in
                           sorted(c.values[f], key=lambda k: str(k[1]))][:20],
            } for f in c.fields
        },
    }
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(out, fh, ensure_ascii=False, indent=1)
    print(f"JSON: {path}")


# --- self-test ------------------------------------------------------------

def self_test() -> int:
    """Synthetic cards on disk: one axis rotated, one constant, one absent -
    plus the refusal on an empty corpus. Asserts about the VERDICT, not about
    "it ran"."""
    import shutil
    import tempfile

    tmp = tempfile.mkdtemp(prefix="t153_selftest_")
    try:
        # -- corpus with a rotated and a constant axis --------------------
        cat = os.path.join(tmp, "corpus", "CAMPAIGN_A")
        os.makedirs(cat)
        for i, step in enumerate((10.0, 20.0, 30.0, 20)):
            card = {
                "run_id": f"r{i}",
                "config": {
                    "grid_step_base_pips_buy": step,     # rotated: 10/20/30
                    "grid_stop_base_buy": 7,             # constant
                    "use_adx_gate": False,               # constant flag
                },
                # a fat tail after config - the reader must never need it
                "test_runs": [{"cycles": [{"levels": 3}] * 5000}],
            }
            with open(os.path.join(cat, f"card_{i}.json"), "w",
                      encoding="utf-8") as fh:
                json.dump(card, fh)
        # files the census must ignore
        with open(os.path.join(cat, "_scratch.json"), "w",
                  encoding="utf-8") as fh:
            json.dump({"config": {"grid_step_base_pips_buy": 999}}, fh)
        with open(os.path.join(cat, "manifest.json"), "w",
                  encoding="utf-8") as fh:
            json.dump({"config": {"grid_step_base_pips_buy": 888}}, fh)

        c = scan(os.path.join(tmp, "corpus"), DEFAULT_LIMIT, progress=False)
        assert c.n_dirs == 1, c.n_dirs
        assert c.n_cards == 4, c.n_cards
        # rotated axis: 3 distinct (20.0 and 20 are ONE value), and 999/888
        # from the ignored files did not leak in
        nd = c.n_distinct("grid_step_base_pips_buy")
        assert nd == 3, nd
        assert c.rotated("grid_step_base_pips_buy")
        assert c.status("grid_step_base_pips_buy") == "вращалась"
        assert "999" not in [fmt_value(v)
                             for v in c.values["grid_step_base_pips_buy"]]
        assert c.dirs_varied["grid_step_base_pips_buy"] == 1
        # constant axis: present, but blind
        assert c.n_distinct("grid_stop_base_buy") == 1
        assert not c.rotated("grid_stop_base_buy")
        assert c.status("grid_stop_base_buy") == "константа"
        assert c.dirs_varied["grid_stop_base_buy"] == 0
        assert c.cards_with["grid_stop_base_buy"] == 4
        # a field no card carried: unobserved, and said so
        assert c.n_distinct("gap_lot_koef_base_buy") == 0
        assert c.status("gap_lot_koef_base_buy") == "нет в карточках"
        assert c.cards_with["gap_lot_koef_base_buy"] == 0
        # the dead-end and arm-sweep markers are wired to real field names
        assert set(DEAD_END_AXES) <= set(TUNABLE_FIELDS)
        assert set(ARM_SWEEP_AXES) <= set(TUNABLE_FIELDS)
        # families are assigned, none falls through unlabelled by mistake
        assert family_of("guard_bite_interval_sec") == "гарды"
        assert family_of("grid_step_base_pips_buy") == "шаг"
        assert family_of("take_proffit_level3_base_buy") == "ярусы"
        assert family_of("take_proffit_base_pips_buy") == "тейк"
        assert family_of("gap_lot_koef_base_buy") == "гэп-лестница"
        assert family_of("intraday_first_order_window1_start_hour") == "расписания"

        # -- drilldown names the catalog that moved the axis ---------------
        ct = scan(os.path.join(tmp, "corpus"), DEFAULT_LIMIT, progress=False,
                  track="grid_step_base_pips_buy")
        assert list(ct.track_dirs) == ["CAMPAIGN_A"], ct.track_dirs
        assert len(ct.track_dirs["CAMPAIGN_A"]) == 3
        ct2 = scan(os.path.join(tmp, "corpus"), DEFAULT_LIMIT, progress=False,
                   track="grid_stop_base_buy")
        assert len(ct2.track_dirs["CAMPAIGN_A"]) == 1

        # -- empty corpus: refusal, not an empty table --------------------
        empty = os.path.join(tmp, "empty")
        os.makedirs(empty)
        c2 = scan(empty, DEFAULT_LIMIT, progress=False)
        assert c2.n_dirs == 0 and c2.n_cards == 0
        rc = verdict(c2)
        assert rc == 2, rc

        # -- a config that is not an object must not be mistaken for one --
        odd = os.path.join(tmp, "odd")
        os.makedirs(odd)
        with open(os.path.join(odd, "c.json"), "w", encoding="utf-8") as fh:
            fh.write('{"config": null, "other": {"grid_stop_base_buy": 5}}')
        c3 = scan(odd, DEFAULT_LIMIT, progress=False)
        assert c3.n_cards == 0 and c3.n_unreadable == 1, (c3.n_cards,
                                                          c3.n_unreadable)
        assert not c3.arm_dirs, c3.arm_dirs

        # -- an --arms sweep result must be RECOGNISED, not counted as a
        #    silent axis: it is the instrument's own blind spot ------------
        arm = os.path.join(tmp, "arms")
        os.makedirs(arm)
        with open(os.path.join(arm, "runs.json"), "w", encoding="utf-8") as fh:
            json.dump([{"arm": "g700", "window": ["2022-06-01", "2022-09-01"],
                        "net_profit": 1.0}], fh)
        c4 = scan(arm, DEFAULT_LIMIT, progress=False)
        assert c4.n_cards == 0 and len(c4.arm_dirs) == 1, c4.arm_dirs
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    print("самопроверка t153_axis_census: OK (вращавшаяся ось 3 значения, "
          "константа 1, отсутствующая 0, _/manifest пропущены, пустой корпус "
          "- отказ, config:null не подхвачен, runs.json плечевого свипа "
          "опознан)")
    return 0


def verdict(c: Census) -> int:
    """0 - census built; 2 - refuses to judge (no cards anywhere)."""
    if c.n_cards == 0:
        print("ОТКАЗ СУДИТЬ: в корпусе нет ни одной карточки с config - "
              "перепись осей на пустом корпусе назвала бы слепыми ВСЕ оси")
        return 2
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--root", default=os.path.join(ROOT, "run_catalog"),
                    help="корпус карточек (по умолчанию run_catalog)")
    ap.add_argument("--limit", type=int, default=DEFAULT_LIMIT,
                    help="потолок карточек на каталог")
    ap.add_argument("--workers", type=int, default=DEFAULT_WORKERS,
                    help="потоков на чтение карточек")
    ap.add_argument("--axis", help="разбор одной оси: какие каталоги её "
                                   "двигали и в какие значения")
    ap.add_argument("--json", dest="json_out",
                    help="сохранить перепись в JSON")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args()
    if a.self_test:
        return self_test()
    if not os.path.isdir(a.root):
        print(f"ОТКАЗ СУДИТЬ: нет каталога {a.root}")
        return 2
    if a.axis and a.axis not in TUNABLE_FIELDS:
        print(f"ОТКАЗ СУДИТЬ: {a.axis} нет в TUNABLE_FIELDS - перепись судит "
              f"только оси оптимизатора")
        return 2
    print(f"перепись осей по {a.root} (потолок {a.limit} карточек на каталог, "
          f"потоков {a.workers})")
    c = scan(a.root, a.limit, workers=a.workers, track=a.axis)
    rc = verdict(c)
    if rc:
        return rc
    if a.axis:
        report_axis(c, a.axis)
    else:
        report(c, a.root, a.limit)
    if a.json_out:
        dump_json(c, a.json_out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
