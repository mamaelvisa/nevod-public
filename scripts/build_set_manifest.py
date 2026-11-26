# -*- coding: utf-8 -*-
"""Correlates every downloaded community .set (sets_tlap_2738/*.set) with
the forum post that shared it (sets_tlap_2738/_topic_index.json), detects
which currency pair each set was built for, and writes a review manifest
BEFORE any real backtesting starts - "само собой определи для какой пары
собран сет перед тестированием, не перепутай" (user request, 2026-07-15)
means getting this right matters more than getting it fast; ambiguous
cases are flagged for manual review, not guessed.

Symbol detection, in order of trust:
1. set_pair= inside the .set file itself (free text, often absent/messy,
   but authoritative when it parses to a real symbol).
2. The original filename (community authors overwhelmingly name files
   after the pair - confirmed by eye across a real sample).
3. The correlated post's own text (author's own description, if a pair
   is unambiguously mentioned).
A set matching NONE of these, or matching CONFLICTING symbols across
sources, goes to "unknown"/"ambiguous" rather than a guess.

Post correlation: sets_tlap_2738/_index.json maps each downloaded file's
numeric id -> its own /uploads/... href (direct .set) or its containing
archive's href (files harvested out of a zip/rar/7z all share the
archive's id/href, per fetch_tlap_sets.py's _harvest_sets_from_archive).
_topic_index.json maps each post -> the hrefs it embedded. Matching
those two hrefs finds which post published a given file - direct hit for
standalone .set uploads, "this archive's post" for archive-derived ones
(individual sets inside an archive have no post of their own - the
archive's post is the closest available authorship record).

Output: sets_tlap_2738/_manifest.json, one entry per .set file:
{filename, file_id, symbol, symbol_source, symbol_confidence,
 post_id, author, date, permalink, description, archive_source}
"""
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from python_bridge.set_converter import parse_set_file  # noqa: E402

OUT_DIR = os.path.join(ROOT, "sets_tlap_2738")
FILES_INDEX_PATH = os.path.join(OUT_DIR, "_index.json")
TOPIC_INDEX_PATH = os.path.join(OUT_DIR, "_topic_index.json")
MANIFEST_PATH = os.path.join(OUT_DIR, "_manifest.json")

# broad enough to catch anything reasonably tradeable - filtering down to
# "symbols we actually have ticks for" happens in a LATER pipeline step,
# not here (this manifest is meant to stay useful for that future step
# too, not just today's cached-symbol subset).
_PAIRS = [
    "EURUSD", "GBPUSD", "USDJPY", "USDCHF", "USDCAD", "AUDUSD", "NZDUSD",
    "EURJPY", "EURGBP", "EURCHF", "EURCAD", "EURAUD", "EURNZD",
    "GBPJPY", "GBPCHF", "GBPCAD", "GBPAUD", "GBPNZD",
    "AUDJPY", "AUDCAD", "AUDCHF", "AUDNZD",
    "CADJPY", "CADCHF", "NZDJPY", "NZDCAD", "NZDCHF", "CHFJPY",
    "XAUUSD", "XAGUSD", "XAUEUR", "XAUAUD",
]
# NOT \b...\b: \b is a transition between \w and non-\w, and "_" IS \w,
# so \bEURUSD\b never fires in "..._EURUSD-2014..." (a hugely common
# naming pattern in this corpus - confirmed live, this was silently
# eating most filename-based detections). Only exclude adjacent LETTERS
# (so "EURUSDX" doesn't false-positive as EURUSD) - digits/underscores/
# hyphens are all valid, real boundaries here.
_PAIR_RE = re.compile(r"(?<![A-Za-z])(" + "|".join(_PAIRS) + r")(?![A-Za-z])", re.IGNORECASE)


def _detect_from_text(text: str) -> set[str]:
    return {m.upper() for m in _PAIR_RE.findall(text or "")}


def _detect_symbol(set_path: str, filename: str, post_text: str) -> tuple[str | None, str, str]:
    """Returns (symbol, source, confidence) - confidence is "high" (single
    consistent signal or set_pair itself) or "low" (had to fall back past
    set_pair/filename disagreement or multiple candidates)."""
    try:
        kv = parse_set_file(set_path)
        pair_field = (kv.get("set_pair") or "").strip()
    except Exception:  # noqa: BLE001
        pair_field = ""
    field_syms = _detect_from_text(pair_field)
    name_syms = _detect_from_text(filename)
    text_syms = _detect_from_text(post_text)

    if len(field_syms) == 1:
        return next(iter(field_syms)), "set_pair field", "high"
    if len(name_syms) == 1:
        return next(iter(name_syms)), "filename", "high"
    # both empty/ambiguous on the two strong signals - try post text alone
    if len(text_syms) == 1:
        return next(iter(text_syms)), "post text", "low"
    # multiple candidates anywhere - only trust if EVERY non-empty source agrees
    all_nonempty = [s for s in (field_syms, name_syms, text_syms) if s]
    if all_nonempty and all(s == all_nonempty[0] for s in all_nonempty) and len(all_nonempty[0]) == 1:
        return next(iter(all_nonempty[0])), "multi-source agreement", "high"
    if len(name_syms) > 1:
        return None, f"filename ambiguous: {sorted(name_syms)}", "none"
    return None, "no reliable signal", "none"


def main() -> None:
    with open(FILES_INDEX_PATH, encoding="utf-8") as f:
        files_index = json.load(f)

    topic_index = {}
    if os.path.exists(TOPIC_INDEX_PATH):
        with open(TOPIC_INDEX_PATH, encoding="utf-8") as f:
            topic_index = json.load(f)
    # 2026-07-15 real bug fixed: actual file attachments render as
    # <a class="ipsAttachLink" href=".../attachment.php?id=NNN&key=...">,
    # NOT a plain /uploads/... link (those are just inline images) -
    # confirmed live (History.ex4/ex5 on a real post). crawl_tlap_topic.py
    # now extracts these into each post's "attach_ids" list, using the
    # SAME numeric id _index.json's own "id" field carries - direct,
    # exact match, no href-format guessing needed at all.
    #
    # A post can be a QUOTE of an earlier one (confirmed live: a reply
    # quoting the original poster re-embeds the same attachment id) - when
    # multiple posts reference the same attach_id, keep the one with the
    # SMALLEST "page" (earliest in the thread) as the original; a tie
    # within one page keeps whichever was seen first (dict insertion
    # order, itself already page-then-DOM order).
    post_by_attach_id: dict[str, str] = {}
    for post_id, post in topic_index.items():
        for aid in post.get("attach_ids", []):
            cur = post_by_attach_id.get(aid)
            if cur is None or topic_index[cur]["page"] > post["page"]:
                post_by_attach_id[aid] = post_id

    manifest = []
    counts_by_symbol: dict[str, int] = {}
    unknown_count = 0
    correlated_count = 0

    set_files = [f for f in os.listdir(OUT_DIR) if f.lower().endswith(".set")]
    print(f"scanning {len(set_files)} .set files...", flush=True)

    for fname in sorted(set_files):
        file_id = fname.split("_", 1)[0]
        set_path = os.path.join(OUT_DIR, fname)
        post_id = post_by_attach_id.get(file_id)
        post = topic_index.get(post_id, {}) if post_id else {}
        if post_id:
            correlated_count += 1

        symbol, source, confidence = _detect_symbol(set_path, fname, post.get("text", ""))
        if symbol is None:
            unknown_count += 1
        else:
            counts_by_symbol[symbol] = counts_by_symbol.get(symbol, 0) + 1

        is_archive_derived = file_id in files_index.get("archives", {})
        manifest.append({
            "filename": fname,
            "file_id": file_id,
            "symbol": symbol,
            "symbol_source": source,
            "symbol_confidence": confidence,
            "post_id": post_id,
            "author": post.get("author"),
            "date": post.get("date"),
            "permalink": post.get("permalink"),
            "description": (post.get("text") or "")[:2000],
            "archive_source": files_index["archives"][file_id]["name"] if is_archive_derived else None,
        })

    with open(MANIFEST_PATH, "w", encoding="utf-8") as f:
        json.dump(manifest, f, ensure_ascii=False, indent=1)

    print(f"\ntotal: {len(manifest)}, correlated to a post: {correlated_count}, "
          f"symbol unknown/ambiguous: {unknown_count}", flush=True)
    print("by symbol:", flush=True)
    for sym, n in sorted(counts_by_symbol.items(), key=lambda kv: -kv[1]):
        print(f"  {sym}: {n}", flush=True)
    print(f"\nmanifest written -> {MANIFEST_PATH}", flush=True)


if __name__ == "__main__":
    main()
