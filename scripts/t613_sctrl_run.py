# -*- coding: utf-8 -*-
"""T-613 SURFACE: the 4 candidate-control cells (the S2 baseline - the CANDIDATE itself, not
the twin). A proper script because a multiline python -c inside a detach wrapper hangs on the
quote (the 27.11 lesson).

    python -X utf8 scripts/t613_sctrl_run.py
    python -X utf8 scripts/t613_sctrl_run.py --self-test
"""
# table:ok - the baseline cells, not a verdict table
from __future__ import annotations

import argparse
import sys

sys.path.insert(0, "scripts")
import t613_surface_run as S       # noqa: E402
import t687_falling_tier as T7     # noqa: E402


def full() -> int:
    for sym in S.TARGETS:
        for era in S.ERAS:
            arm, patch = S.arms_of(sym, era)["ctrl"]
            out = S.run_cell(sym, era, arm, patch)          # already a summary dict
            print(f"[sctrl] {sym} {era}: {out}", flush=True)
            freed = T7._drop_sidecars(sym, era)
            if freed:
                print(f"[sctrl] {sym} {era}: освобождено {freed} сайдкаров", flush=True)
    return 0


def self_test() -> int:
    for sym in S.TARGETS:
        for era in S.ERAS:
            assert S.candidate_patch(sym, era) is not None
    print("самопроверка t613_sctrl_run: OK")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description="T-613 surface candidate controls")
    ap.add_argument("--self-test", action="store_true")
    args = ap.parse_args()
    if args.self_test:
        return self_test()
    return full()


if __name__ == "__main__":
    sys.exit(main())
