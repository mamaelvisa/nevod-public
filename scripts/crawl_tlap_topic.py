# -*- coding: utf-8 -*-
"""Crawl the full tlap.club topic 2738 thread (~786 pages, 2026-07-15) -
NOT the /theme_files_view/ file listing (see fetch_tlap_sets.py for that) -
to correlate each uploaded .set/archive with the POST that shared it:
author, publication date, the author's own description text, and a
permalink - context a bare file listing can't give (the file listing has
no post text at all). User's own framing: "тебе надо пройти по теме...
и соотнести темы, где публиковались сеты авторами с самими сетами...
расширь заметки по сетам - краткое описание сета от автора... ссылка на
тему... ссылка на отчеты тестера если есть."

Deliberately slower/more polite than fetch_tlap_sets.py's already-polite
pacing ("не спеша, не пугай сервер" - explicit user emphasis, stronger
than the file-listing scrape's "не бомбя") - this is a much bigger crawl
(786 vs 188 pages) and purely informational, no urgency.

Output:
- sets_tlap_2738/_topic_index.json: {post_id: {author, author_id, date,
  text, uploads: [href,...], permalink, page}} for EVERY post in the
  thread - checkpointed every 20 pages (resumable: pages already present
  in the checkpoint are skipped on a re-run).
- sets_tlap_2738/DENYA_kamikaze/: every post by forum user "DENYA" saved
  as its own readable .txt (date/permalink/text) plus copies of anything
  they attached - a separate user request, same crawl ("сохрани в
  отдельную папочку наработки и комментарии юзера DENYA - он проводил
  интересные эксперименты с сетами-камикадзе"), author match is
  case-insensitive substring on the post-username.
"""
import json
import os
import random
import re
import time

import requests
from bs4 import BeautifulSoup

TOPIC_ID = 2738
TOPIC_SLUG = "sovetnik-forex-setka-trader-mod-i-ea-setka"
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "sets_tlap_2738")
INDEX_PATH = os.path.join(OUT, "_topic_index.json")
DENYA_DIR = os.path.join(OUT, "DENYA_kamikaze")
os.makedirs(OUT, exist_ok=True)
os.makedirs(DENYA_DIR, exist_ok=True)

_BASE = "https://tlap.club"
_TOPIC_URL = f"{_BASE}/topic/{TOPIC_ID}-{TOPIC_SLUG}/"
_DENYA_MATCH = "denya"


def _fetch_page(session: requests.Session, page: int) -> str:
    # 2026-07-15 real bug fixed: this topic view paginates via a PATH
    # SEGMENT (/page/N/), NOT a ?page=N query param (unlike
    # /theme_files_view/, where ?page=N genuinely works - confirmed
    # separately for that one in fetch_tlap_sets.py). ?page=N here was
    # silently ignored - every "page" fetched was actually the same
    # page 1 over and over (confirmed live: page 5 via the old scheme
    # returned identical post IDs to page 1) - the crawl ran to
    # "completion" across all 786 supposed pages while only ever
    # indexing the same first 25 posts, net result 25 posts total
    # instead of the ~19,650 expected. Found by following a real
    # ?do=findComment&comment=<id> redirect, which resolved to
    # .../page/213/#comment-<id> - that's the actual URL scheme.
    r = session.get(f"{_TOPIC_URL}page/{page}/", timeout=30)
    r.raise_for_status()
    return r.text


def _total_pages(html: str) -> int:
    # same encoding-agnostic anchor as fetch_tlap_sets.py's total_pages -
    # the surrounding Cyrillic label text is fine in the real response
    # bytes (confirmed - a terminal-display artifact only, not real
    # corruption), but anchoring on the HTML comments either side of the
    # bare page numbers is robust regardless.
    m = re.search(r"<!-- -->(\d+)<!-- -->[^<]*<!-- -->(\d+)</span>", html)
    return int(m.group(2)) if m else 1


def _parse_posts(html: str, page: int) -> dict:
    soup = BeautifulSoup(html, "html.parser")
    posts = {}
    for art in soup.select("article[id^=comment-]"):
        post_id = art.get("id", "")
        author_tag = art.select_one("a.post-username")
        time_tag = art.select_one("time")
        content = art.select_one("div.post-content")
        uploads = [a.get("href") for a in content.select('a[href*="/uploads/"]')] if content else []
        # 2026-07-15 real bug fixed: actual FILE attachments (the .set
        # files this whole crawl exists to correlate) are NOT plain
        # /uploads/... links - they're rendered as <a class="ipsAttachLink"
        # href="/applications/core/interface/file/attachment.php?id=NNN&
        # key=...">Name</a> (the OLD/legacy IPS attachment URL scheme,
        # distinct from theme_files_view's newer direct /uploads/ paths) -
        # confirmed live on a real post with History.ex4/ex5 attachments.
        # /uploads/ links above are just INLINE content (images mostly);
        # attach_ids is the real, precise correlation key against
        # _index.json's own "id" field (same numeric IDs, confirmed).
        attach_ids = []
        for a in art.select("a.ipsAttachLink[href]"):
            m = re.search(r"[?&]id=(\d+)", a.get("href", ""))
            if m:
                attach_ids.append(m.group(1))
        posts[post_id] = {
            "author": author_tag.get_text(strip=True) if author_tag else "unknown",
            "author_href": author_tag.get("href") if author_tag else None,
            "date": time_tag.get("datetime") if time_tag else None,
            "text": content.get_text("\n", strip=True) if content else "",
            "uploads": [u for u in uploads if u],
            "attach_ids": attach_ids,
            "permalink": f"{_TOPIC_URL}?page={page}#{post_id}",
            "page": page,
        }
    return posts


def _save_denya_post(session: requests.Session, post_id: str, post: dict) -> None:
    safe_id = re.sub(r"[^\w.\-]+", "_", post_id)
    txt_path = os.path.join(DENYA_DIR, f"{safe_id}.txt")
    if not os.path.exists(txt_path):
        with open(txt_path, "w", encoding="utf-8") as f:
            f.write(f"author: {post['author']}\ndate: {post['date']}\n"
                     f"permalink: {post['permalink']}\n\n{post['text']}\n")
    for href in post["uploads"]:
        fname = re.sub(r"[^\w.\-]+", "_", href.rsplit("/", 1)[-1])
        dest = os.path.join(DENYA_DIR, f"{safe_id}_{fname}")
        if os.path.exists(dest):
            continue
        try:
            r = session.get(_BASE + href, timeout=30)
            r.raise_for_status()
            with open(dest, "wb") as f:
                f.write(r.content)
        except Exception as e:  # noqa: BLE001
            print(f"  DENYA attachment FAIL {href}: {e}", flush=True)


def main() -> None:
    session = requests.Session()
    session.headers.update({"User-Agent": "Mozilla/5.0"})

    index: dict = {}
    done_pages: set[int] = set()
    if os.path.exists(INDEX_PATH):
        with open(INDEX_PATH, encoding="utf-8") as f:
            index = json.load(f)
        done_pages = {p["page"] for p in index.values()}
        print(f"resuming: {len(index)} posts / {len(done_pages)} pages already indexed", flush=True)

    first_html = _fetch_page(session, 1)
    total_pages = _total_pages(first_html)
    print(f"topic {TOPIC_ID}: {total_pages} pages", flush=True)

    denya_count = 0
    for page in range(1, total_pages + 1):
        if page in done_pages:
            continue
        html = first_html if page == 1 else _fetch_page(session, page)
        posts = _parse_posts(html, page)
        index.update(posts)
        for post_id, post in posts.items():
            if _DENYA_MATCH in post["author"].lower():
                _save_denya_post(session, post_id, post)
                denya_count += 1
        if page % 20 == 0 or page == total_pages:
            with open(INDEX_PATH, "w", encoding="utf-8") as f:
                json.dump(index, f, ensure_ascii=False, indent=1)
            print(f"  page {page}/{total_pages}, {len(index)} posts indexed, "
                  f"{denya_count} DENYA posts so far", flush=True)
        if page < total_pages:
            # 2026-07-15, user request ("сделай обход в этот раз быстрее") -
            # tightened from 1.5-2.5s: the first full run of this crawl
            # (786 pages at the old pace) completed clean, no timeouts/
            # errors, unlike fetch_tlap_sets.py's archive downloads which
            # DID show real throttling signs around the same time - plain
            # topic-page GETs seem to have real headroom. Still not zero -
            # this is still hundreds of sequential requests to someone
            # else's server.
            time.sleep(0.4 + random.uniform(0, 0.4))

    with open(INDEX_PATH, "w", encoding="utf-8") as f:
        json.dump(index, f, ensure_ascii=False, indent=1)
    print(f"DONE: {len(index)} posts indexed, {denya_count} DENYA posts saved to {DENYA_DIR}", flush=True)


if __name__ == "__main__":
    main()
