# -*- coding: utf-8 -*-
"""Feed for a DISTILLATION session (справочник Старика, task #17): dump a
page range of the raw thread as readable text, pre-filtered to what's
worth reading - Старик's own posts, posts that QUOTE him (the dialogues
where the methodology usually lives), and other substantive posts (long,
not just "спасибо"). The distillation session reads THIS output, never
knowledge/raw/posts.jsonl itself.

Usage:
    python scripts/distill_slice.py --pages 1-50 [--all] [--min-len 300]
    (--all disables the author filter; default keeps Старик + quoting +
     long posts)
"""
import argparse
import json
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
STARIK_ID = "12184"


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--pages", required=True, help="e.g. 1-50")
    ap.add_argument("--min-len", type=int, default=300,
                    help="non-Starik posts shorter than this are dropped unless they quote him")
    ap.add_argument("--all", action="store_true")
    args = ap.parse_args()
    lo, hi = (int(x) for x in args.pages.split("-"))

    kept = skipped = 0
    with open(os.path.join(ROOT, "knowledge", "raw", "posts.jsonl"), encoding="utf-8") as f:
        for line in f:
            p = json.loads(line)
            if not (lo <= p["page"] <= hi):
                continue
            is_starik = p["author_id"] == STARIK_ID
            quotes_starik = any(q["author"] == "Старик" for q in p["quotes"])
            substantive = len(p["text"]) >= args.min_len
            if not (args.all or is_starik or quotes_starik or substantive):
                skipped += 1
                continue
            kept += 1
            tag = "СТАРИК" if is_starik else ("→старику" if quotes_starik else "юзер")
            print(f"=== стр.{p['page']} [{tag}] {p['author']} {p['datetime'][:10]} ===")
            for q in p["quotes"]:
                print(f"  [цит. {q['author']}]: {q['text'][:300]}")
            print(p["text"])
            print()
    print(f"# kept {kept}, skipped {skipped} (pages {lo}-{hi})")


if __name__ == "__main__":
    main()
