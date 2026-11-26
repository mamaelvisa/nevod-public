# -*- coding: utf-8 -*-
"""Prediction error of the memory estimator, LOCAL vs REMOTE, from the logs.

Why this exists (T-050, 2026-08-15). The campaign path prints one
`[mem-calibration]` line per finished trial, and until 2026-08-15 the
REMOTE path passed no estimate at all: `estimated_memory_mb=nan` on
19 968 of 27 418 lines under run_catalog/_queue (72.8%). The estimator
was therefore blind on the majority of trials - and blind precisely on
the ones the farm's width is sized for.

Fixing the emitter is only half. A fixed emitter whose output nobody
reads is the same failure as no fix (CLAUDE.md's "a tool nothing calls").
So this is the reader, and it answers the question T-050's acceptance
actually asks: is the estimator's error the SAME on both sides? It may
well not be - different machine, different allocator, different worker
count - and a single pooled number would hide that.

Reading the output:
  отношение оценка/факт   1.0 = perfect. Above 1 = over-reserved (costs
                          farm width). Below 1 = UNDER-reserved, which is
                          what drove FARMNODE into swap on 2026-08-14 (T-003).
  доля занижений          share of trials whose real peak exceeded the
                          estimate. This is the dangerous tail, not the
                          median - one under-estimate can swap the box.

Usage:
  python -X utf8 scripts/mem_calibration_error.py
  python -X utf8 scripts/mem_calibration_error.py --logs "run_catalog/_queue/**/*.log"
  python -X utf8 scripts/mem_calibration_error.py --check   # exit 1 on a blind share

--check judges ONLY lines emitted after the T-050 fix (they carry
`where=`); pre-fix lines cannot be judged and are counted separately.
It exits 2, not 0, when there are no post-fix lines at all - "nothing to
check" is a distinct answer from "checked and clean", and this project
has already been bitten once by a report that printed 0 and read as
success (docs/FINDINGS.md, "молчаливый ноль").
"""
from __future__ import annotations

import argparse
import glob
import math
import re
import statistics
import sys

# Parsed as unordered key=value tokens after the tag, NOT as one ordered
# regex. Three emitters print this tag with three different tails
# (optimize_supervisor_config_fast.py's campaign line, scripts/
# run_fixed_pass.py's deposit=/host= line, and every pre-2026-08-15 line
# with no `where=` at all), and a positional pattern silently drops
# whichever shape it was not written for - the exact "silent default on a
# foreign structure" class this project keeps paying for. Unordered
# key=value also survives a future field being inserted in the middle.
_TAG = "[mem-calibration]"
_KV_RE = re.compile(r"(\w+)=(\S+)")


class Record:
    __slots__ = ("run_id", "tick_count", "peak_mb", "est_mb", "where")

    def __init__(self, run_id: str, tick_count: int, peak_mb: float,
                 est_mb: float | None, where: str | None):
        self.run_id = run_id
        self.tick_count = tick_count
        self.peak_mb = peak_mb
        self.est_mb = est_mb          # None = the line carried no usable estimate
        self.where = where            # None = pre-T-050 line, side unknown

    @property
    def ratio(self) -> float | None:
        if self.est_mb is None or self.peak_mb <= 0:
            return None
        return self.est_mb / self.peak_mb


def _num(kv: dict, key: str) -> float | None:
    raw = kv.get(key)
    if raw is None:
        return None
    try:
        val = float(raw)
    except ValueError:
        return None            # "nan", "None", or anything else non-numeric
    return None if math.isnan(val) else val


def parse_lines(text: str) -> list[Record]:
    """Every [mem-calibration] line in `text`, whatever shape it is.

    A line without a usable peak_memory_mb is skipped (nothing to compare
    an estimate against); a line without an estimate is KEPT, because the
    count of those is the whole point of T-050.
    """
    out: list[Record] = []
    for line in text.splitlines():
        idx = line.find(_TAG)
        if idx < 0:
            continue
        kv = dict(_KV_RE.findall(line[idx + len(_TAG):]))
        peak = _num(kv, "peak_memory_mb")
        ticks = _num(kv, "tick_count")
        if peak is None or ticks is None:
            continue
        out.append(Record(
            run_id=kv.get("run", "?"),
            tick_count=int(ticks),
            peak_mb=peak,
            est_mb=_num(kv, "estimated_memory_mb"),
            where=kv.get("where"),
        ))
    return out


def load(globs: list[str]) -> list[Record]:
    records: list[Record] = []
    for pattern in globs:
        for path in sorted(set(glob.glob(pattern, recursive=True))):
            try:
                with open(path, encoding="utf-8", errors="replace") as f:
                    text = f.read()
            except OSError:
                continue
            records.extend(parse_lines(text))
    return records


def summarize(records: list[Record]) -> dict:
    """Per-side stats. Keys are the `where` value; None becomes '(до T-050)'."""
    buckets: dict[str, list[Record]] = {}
    for r in records:
        buckets.setdefault(r.where or "(до T-050)", []).append(r)

    out = {}
    for side, rs in sorted(buckets.items()):
        ratios = [r.ratio for r in rs if r.ratio is not None]
        blind = sum(1 for r in rs if r.est_mb is None)
        stats = {
            "строк": len(rs),
            "без оценки": blind,
            "доля без оценки": blind / len(rs) if rs else 0.0,
            "с оценкой": len(ratios),
        }
        if ratios:
            stats.update({
                "медиана оценка/факт": statistics.median(ratios),
                "среднее оценка/факт": statistics.fmean(ratios),
                "доля занижений": sum(1 for x in ratios if x < 1.0) / len(ratios),
                "худшее занижение": min(ratios),
                "худший перезаклад": max(ratios),
            })
        out[side] = stats
    return out


def _fmt(side: str, s: dict) -> str:
    head = (f"  {side:<14} строк {s['строк']:>7}   без оценки {s['без оценки']:>7} "
            f"({s['доля без оценки'] * 100:.1f}%)")
    if "медиана оценка/факт" not in s:
        return head + "\n      (ни одной строки с числом - ошибку считать не из чего)"
    return head + (
        f"\n      оценка/факт: медиана {s['медиана оценка/факт']:.2f}, "
        f"среднее {s['среднее оценка/факт']:.2f}, "
        f"разброс {s['худшее занижение']:.2f}..{s['худший перезаклад']:.2f}"
        f"\n      доля занижений (факт выше оценки): "
        f"{s['доля занижений'] * 100:.1f}% из {s['с оценкой']}"
    )


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--logs", action="append", default=None,
                    help="glob над логами (можно повторять); по умолчанию очередь и logs/")
    ap.add_argument("--check", action="store_true",
                    help="выйти с ошибкой, если доля слепых строк после T-050 велика")
    ap.add_argument("--max-blind", type=float, default=5.0,
                    help="порог доли строк без оценки, проценты (по умолчанию 5)")
    args = ap.parse_args(argv)

    globs = args.logs or ["run_catalog/_queue/**/*.log", "logs/**/*.log"]
    records = load(globs)
    if not records:
        print("ни одной строки [mem-calibration] не найдено по шаблонам: "
              + ", ".join(globs))
        return 2

    summary = summarize(records)
    print("=" * 72)
    print("ОШИБКА ОЦЕНКИ ПАМЯТИ, ПО СТОРОНАМ")
    print("=" * 72)
    for side, s in summary.items():
        print(_fmt(side, s))
    print("-" * 72)
    print(f"всего строк: {len(records)}")

    post_fix = [r for r in records if r.where is not None]
    if not post_fix:
        print("\nни одной строки НОВОГО формата (с where=) - это логи до правки T-050.")
        print("Сравнить локальные с удалёнными нечем, пока не пройдёт кампания на "
              "исправленном коде.")
        return 2 if args.check else 0

    blind = sum(1 for r in post_fix if r.est_mb is None)
    share = 100.0 * blind / len(post_fix)
    print(f"\nпосле T-050: {len(post_fix)} строк, без оценки {blind} ({share:.1f}%)")
    if args.check and share > args.max_blind:
        print(f"СБОЙ: доля строк без оценки {share:.1f}% выше порога {args.max_blind:.1f}%")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
