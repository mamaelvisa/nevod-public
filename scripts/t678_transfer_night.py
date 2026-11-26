# -*- coding: utf-8 -*-
"""T-678 transfer night orchestrator: 200 cells (10 champions x 10 worlds x 2 arms), ONE python
process per cell (the mmap slice cache forbids two worlds in one process - measured 22.11).

    python -X utf8 scripts/t678_transfer_night.py --identity   # 20 identity cells, the judged mini
    python -X utf8 scripts/t678_transfer_night.py --full       # all 200 cells (detach for the night)

Resume-safe: the matrix lives in logs/t678_transfer_matrix.json; finished cells are skipped.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MATRIX = os.path.join(ROOT, "logs", "t678_transfer_matrix.json")
DRIVER = os.path.join(ROOT, "scripts", "t678_null_transfer.py")
ARMS = ("ar1", "bs")
Q50 = {"ar1": 2.648, "bs": 1.609}      # the null maxima' q50 (linear interp, reader's recount)


def load() -> dict:
    if os.path.exists(MATRIX):
        with open(MATRIX, encoding="utf-8") as fh:
            return json.load(fh)
    return {"cells": {}}


def save(doc: dict) -> None:
    with open(MATRIX, "w", encoding="utf-8") as fh:
        json.dump(doc, fh, indent=1)


def run_one(tag: str, seed: int, champ: int) -> tuple[float, float]:
    key = f"{tag} c{champ} s{seed}"
    cmd = [sys.executable, "-X", "utf8", DRIVER, "--cell", tag, str(seed), str(champ)]
    proc = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True,
                          encoding="utf-8", errors="replace", timeout=3600)
    out = (proc.stdout or "").strip().splitlines()
    if proc.returncode != 0:
        raise SystemExit(f"ячейка {key} упала rc={proc.returncode}:\n"
                         f"{(proc.stdout or '')[-600:]}\n{(proc.stderr or '')[-600:]}")
    m = None
    for line in out:
        mm = re.search(r"champ(\d+) on world(\d+): ([-\d.]+) \(card ([-\d.]+)", line)
        if mm:
            m = (float(mm.group(3)), float(mm.group(4)))
    if m is None:
        raise SystemExit(f"ячейка {key}: нет значения в выводе: {out[-3:]}")
    return m


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--identity", action="store_true")
    ap.add_argument("--full", action="store_true")
    args = ap.parse_args()
    doc = load()
    for tag in ARMS:
        for champ in range(1, 11):
            for seed in range(1, 11):
                if args.identity and seed != champ:
                    continue
                key = f"{tag} c{champ} s{seed}"
                if key in doc["cells"]:
                    continue
                v, card = run_one(tag, seed, champ)
                doc["cells"][key] = {"v": v, "card": card}
                save(doc)
                print(f"{key}: v={v:.4f} card={card:.4f}", flush=True)
    # summary
    ident = {}
    offdiag = {t: [] for t in ARMS}
    for tag in ARMS:
        for champ in range(1, 11):
            for seed in range(1, 11):
                key = f"{tag} c{champ} s{seed}"
                cell = doc["cells"].get(key)
                if not cell:
                    continue
                if seed == champ:
                    ident[key] = cell
                else:
                    offdiag[tag].append(cell["v"])
    lines = ["T-678 TRANSFER SUMMARY"]
    n_ok = sum(1 for c in ident.values()
               if abs(c["v"] - c["card"]) <= 0.005 * abs(c["card"]) + 1e-6)
    lines.append(f"identity: {n_ok} из {len(ident)} в пределах 0.5%")
    for tag in ARMS:
        v = sorted(offdiag[tag])
        if v:
            med = v[len(v) // 2]
            below_own = sum(1 for champ in range(1, 11)
                            for seed in range(1, 11) if seed != champ
                            and doc["cells"].get(f"{tag} c{champ} s{seed}", {}).get("v", 0)
                            < doc["cells"].get(f"{tag} c{champ} s{champ}", {}).get("v", 0))
            below_q50 = sum(1 for x in v if x < Q50[tag])
            lines.append(f"{tag}: offdiag n={len(v)} median={med:.4f} "
                         f"below-own {below_own}/{len(v)} below-q50 {below_q50}/{len(v)}")
    text = "\n".join(lines) + "\n"
    print(text)
    with open(os.path.join(ROOT, "docs", "reports", "T678_transfer.txt"), "w",
              encoding="utf-8") as fh:
        fh.write("ПРОИСХОЖДЕНИЕ: scripts/t678_transfer_night.py; по одной ячейке на процесс "
                 "(mmap-слайс не терпит двух миров в процессе); чемпион каждого мира "
                 "переигран на своём и чужих мирах; единицы - income_per_floor повтора.\n")
        fh.write(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
