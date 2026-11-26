# -*- coding: utf-8 -*-
"""Year-long verification campaign, phase 0: build the manifest.

Scans the community .set library for every symbol with >=1 year of cached
ticks, picks up to SETS_PER_SYMBOL clean-converting sets per symbol
(strict convert, cfg.validate() passes, run_one_trial-compatible: no
CurrencyForMinLot balance-lot sizing, known OpenFirstOrderTF), and writes
run_catalog/YEAR_VERIFY/manifest.json.

  python scripts/year_verify_manifest.py
"""
from __future__ import annotations

import dataclasses
import json
import os
import re
import sys
from datetime import datetime

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

from python_bridge import symbol_spec  # noqa: E402
from python_bridge.config import SupervisorConfig  # noqa: E402
from python_bridge.set_converter import convert_file  # noqa: E402
from python_bridge.basket_builder import conversion_rule_for_currency  # noqa: E402
from pilot_community_sets import build_supervisor_config_dict  # noqa: E402

DATE_FROM = "2024-07-01"
DATE_TO = "2025-07-01"
GRACE_DAYS = 5
SETS_PER_SYMBOL = 6
SET_DIRS = [os.path.join(ROOT, "sets_tlap_2738"), os.path.join(ROOT, "sets")]
OUT_DIR = os.path.join(ROOT, "run_catalog", "YEAR_VERIFY")

# symbols whose LONGEST cached window covers [DATE_FROM, DATE_TO+grace]
# (inventory 2026-07-19; AUD/EUR-minors and USDCAD/USDJPY/GBPUSD only have
# 2025 windows - excluded, "к которому есть скачанные тики" на год)
SYMBOLS = ["AUDCAD", "AUDCHF", "AUDJPY", "AUDNZD", "CADCHF", "CADJPY",
           "CHFJPY", "EURNZD", "EURUSD", "GBPAUD", "GBPCAD", "GBPCHF",
           "GBPJPY", "GBPNZD", "NZDCAD", "NZDCHF", "NZDJPY", "NZDUSD",
           "USDCHF", "XAUUSD"]


def find_sets(symbol: str) -> list[str]:
    sym_re = re.compile(re.escape(symbol), re.IGNORECASE)
    out = []
    for d in SET_DIRS:
        if not os.path.isdir(d):
            continue
        for name in sorted(os.listdir(d)):
            if name.lower().endswith(".set") and sym_re.search(name):
                out.append(os.path.join(d, name))
    return out


def try_convert(path: str, symbol: str):
    """None if unusable, else (cfg_dict, info)."""
    try:
        conv = convert_file(path, strict=True)
    except Exception as e:  # noqa: BLE001
        return None, f"convert: {type(e).__name__}: {e}"
    if conv.unknown:
        return None, f"unknown inputs: {conv.unknown[:3]}"
    raw = conv.raw
    for k in ("S_CurrencyForMinLot", "B_CurrencyForMinLot"):
        if float(raw.get(k, "0") or 0) != 0:
            return None, f"{k}!=0 (balance-lot sizing needs run_interleaved, not run_one_trial)"
    tf_warn = [w for w in conv.warnings if "not a known timeframe constant" in w]
    if tf_warn:
        return None, tf_warn[0]
    try:
        cfg_dict = build_supervisor_config_dict(conv)
        field_names = {f.name for f in dataclasses.fields(SupervisorConfig)}
        cfg = SupervisorConfig(symbol=symbol,
                               **{k: v for k, v in cfg_dict.items() if k in field_names})
    except Exception as e:  # noqa: BLE001
        return None, f"cfg: {type(e).__name__}: {e}"
    # SupervisorConfig.validate() RETURNS a list of problems (it does not
    # raise) - the old code called it and threw the result away, so a set that
    # convert() accepts but the EA's OnInit rejects (e.g. MultLevel3 set while
    # MultLevel2Start=0) slipped into the manifest and only died in the worker
    # (run_one_trial re-validates). Reject it here, at pick time.
    problems = cfg.validate()
    if problems:
        return None, f"validate: {problems[0][:140]}"
    return {"cfg": cfg_dict, "warnings": conv.warnings}, None


def main() -> None:
    os.makedirs(OUT_DIR, exist_ok=True)
    manifest = {"date_from": DATE_FROM, "date_to": DATE_TO, "grace_days": GRACE_DAYS,
                "built_at": datetime.now().isoformat(timespec="seconds"),
                "jobs": [], "skipped_symbols": {}, "rejected_sets": {}}
    for symbol in SYMBOLS:
        spec = symbol_spec.load(symbol)
        conv_rule = conversion_rule_for_currency(spec.currency_profit)
        candidates = find_sets(symbol)
        picked, rejected = [], []
        seen_cfgs = set()
        for path in candidates:
            if len(picked) >= SETS_PER_SYMBOL:
                break
            info, err = try_convert(path, symbol)
            if err:
                rejected.append({"set": os.path.basename(path), "reason": err[:160]})
                continue
            fingerprint = json.dumps(info["cfg"], sort_keys=True)
            if fingerprint in seen_cfgs:
                rejected.append({"set": os.path.basename(path), "reason": "duplicate config"})
                continue
            seen_cfgs.add(fingerprint)
            picked.append({"set_path": path, "set_name": os.path.basename(path),
                           "cfg": info["cfg"], "warnings": info["warnings"]})
        if not picked:
            manifest["skipped_symbols"][symbol] = f"no usable sets ({len(candidates)} candidates)"
        for i, p in enumerate(picked):
            manifest["jobs"].append({
                "key": f"{symbol}_s{i}",
                "symbol": symbol,
                "conversion_pair": conv_rule[0] if conv_rule else None,
                **p,
            })
        manifest["rejected_sets"][symbol] = rejected[:6]
        print(f"{symbol}: {len(picked)} picked of {len(candidates)} candidates", flush=True)

    out = os.path.join(OUT_DIR, "manifest.json")
    json.dump(manifest, open(out, "w", encoding="utf-8"), indent=1, ensure_ascii=False)
    conv_pairs = sorted({j["conversion_pair"] for j in manifest["jobs"] if j["conversion_pair"]})
    print(f"\njobs: {len(manifest['jobs'])}; skipped symbols: {list(manifest['skipped_symbols'])}")
    print(f"conversion pairs needed for {DATE_FROM}..{DATE_TO}+{GRACE_DAYS}d: {conv_pairs}")
    print("->", out)


if __name__ == "__main__":
    main()
