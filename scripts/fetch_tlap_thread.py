# -*- coding: utf-8 -*-
"""Fetch the Setka discussion thread from tlap.club (topic 2738, 786+
pages) into knowledge/raw/posts.jsonl - the L0 layer of the "справочник
Старика" pyramid (task #17). Guest access works for topic pages.

One JSON line per post: {page, comment_id, author, author_id, group,
datetime, text, quotes:[{author, text}]}. Quotes are extracted OUT of the
post body (so `text` is the author's own words) and kept structured -
attribution matters downstream (Старик-canon vs community vs noise).

Resumable: pages already present in the output are skipped (progress by
`page` field), so the fetch can run in polite chunks. ~1.2s between
requests.

Usage:
    python scripts/fetch_tlap_thread.py [--pages 1-786] [--out knowledge/raw/posts.jsonl]
"""
import argparse
import json
import os
import re
import sys
import time
import urllib.request

from bs4 import BeautifulSoup

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BASE = "https://tlap.club/topic/2738-sovetnik-forex-setka-trader-mod-i-ea-setka/"
HEADERS = {"User-Agent": "Mozilla/5.0 (research archival, contact via forum PM)"}


def fetch_page(page: int) -> str:
    url = BASE if page == 1 else f"{BASE}page/{page}/"
    req = urllib.request.Request(url, headers=HEADERS)
    for attempt in range(4):
        try:
            return urllib.request.urlopen(req, timeout=90).read().decode("utf-8", "ignore")
        except Exception:  # noqa: BLE001 - transient network errors: back off and retry
            if attempt == 3:
                raise
            time.sleep(5 * (attempt + 1))


def parse_posts(html: str, page: int) -> list[dict]:
    soup = BeautifulSoup(html, "html.parser")
    out = []
    for art in soup.find_all("article"):
        cid = art.get("id", "")
        if not cid.startswith("elComment_"):
            continue
        author_el = art.select_one(".ipsEntry__username a") or art.select_one(".ipsEntry__username")
        author = author_el.get_text(strip=True) if author_el else "?"
        author_id = ""
        if author_el and author_el.has_attr("href"):
            m = re.search(r"/profiles/(\d+)/", author_el["href"])
            author_id = m.group(1) if m else ""
        group_el = art.select_one(".ipsEntry__group")
        group = group_el.get_text(strip=True) if group_el else ""
        time_el = art.find("time")
        dt = time_el.get("datetime", "") if time_el else ""
        content = art.select_one('[data-role="commentContent"]')
        if content is None:
            continue
        quotes = []
        for bq in content.find_all("blockquote"):
            if bq.attrs is None:
                continue  # nested quote already gone with its decomposed parent
            cite = bq.get("data-ipsquote-username") or ""
            qtext = bq.get_text(" ", strip=True)
            quotes.append({"author": cite, "text": qtext[:2000]})
            bq.decompose()  # keep `text` = the author's own words only
        text = content.get_text("\n", strip=True)
        out.append({
            "page": page, "comment_id": cid.replace("elComment_", ""),
            "author": author, "author_id": author_id, "group": group,
            "datetime": dt, "text": text, "quotes": quotes,
        })
    return out


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--pages", default="1-786", help="e.g. 1-786 or 42-60")
    ap.add_argument("--out", default=os.path.join(ROOT, "knowledge", "raw", "posts.jsonl"))
    ap.add_argument("--sleep", type=float, default=1.2)
    args = ap.parse_args()

    lo, hi = (int(x) for x in args.pages.split("-"))
    os.makedirs(os.path.dirname(args.out), exist_ok=True)

    done_pages: set[int] = set()
    if os.path.exists(args.out):
        with open(args.out, encoding="utf-8") as f:
            for line in f:
                try:
                    done_pages.add(json.loads(line)["page"])
                except (json.JSONDecodeError, KeyError):
                    pass
    todo = [p for p in range(lo, hi + 1) if p not in done_pages]
    print(f"pages requested {lo}-{hi}; already have {len(done_pages)}; to fetch: {len(todo)}", flush=True)

    with open(args.out, "a", encoding="utf-8") as f:
        for i, page in enumerate(todo, 1):
            posts = parse_posts(fetch_page(page), page)
            for p in posts:
                f.write(json.dumps(p, ensure_ascii=False) + "\n")
            f.flush()
            if i % 20 == 0 or i == len(todo):
                print(f"  [{i}/{len(todo)}] page {page}: {len(posts)} posts", flush=True)
            time.sleep(args.sleep)
    print("done", flush=True)


if __name__ == "__main__":
    main()
