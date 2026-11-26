# -*- coding: utf-8 -*-
"""Fetch tlap.club topic 2738 (the Setka thread) on the forum's NEW engine (since autumn 2026 the IPS markup
of scripts/fetch_tlap_thread.py is gone: <article id="comment-N"> with .post-username / .post-group /
time[datetime] / .post-content, images served from /api/media/...). The old parser returns 0 posts there.

Operator's word in the chat, 08.11.2026: download from this site is allowed, pages 550..788.

One JSON line per post: {page, comment_id, num, author, group, datetime, text, quotes:[text], images:[url],
attachments:[url]}; quotes are taken OUT of the post body (text = the author's own words), as in the old layer.
Resumable by page; ~1.5 s between requests (polite). Images are downloaded separately (--images) into a folder
named by the caller, one file per URL, skipping what is already there.

Usage:
    python -X utf8 scripts/fetch_tlap_thread2.py --pages 550-788 [--out knowledge/raw/posts_v2.jsonl]
    python -X utf8 scripts/fetch_tlap_thread2.py --images D:/tlap_media [--pages 550-788]
    python -X utf8 scripts/fetch_tlap_thread2.py --self-test
"""
import argparse
import hashlib
import json
import os
import re
import sys
import time
import urllib.request

from bs4 import BeautifulSoup

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SITE = "https://tlap.club"
BASE = SITE + "/topic/2738-sovetnik-forex-setka-trader-mod-i-ea-setka/"
HEADERS = {"User-Agent": "Mozilla/5.0 (research archival of a public forum thread)"}
OUT = os.path.join(ROOT, "knowledge", "raw", "posts_v2.jsonl")
PAUSE = 1.5


def get(url: str, binary: bool = False):
    req = urllib.request.Request(url, headers=HEADERS)
    for attempt in range(4):
        try:
            data = urllib.request.urlopen(req, timeout=90).read()
            return data if binary else data.decode("utf-8", "ignore")
        except Exception:  # noqa: BLE001 - transient network errors: back off and retry
            if attempt == 3:
                raise
            time.sleep(5 * (attempt + 1))


def page_url(page: int) -> str:
    return BASE if page == 1 else "%spage/%d/" % (BASE, page)


def absolute(u: str) -> str:
    return u if u.startswith("http") else SITE + u


def parse_posts(html: str, page: int) -> list:
    soup = BeautifulSoup(html, "html.parser")
    out = []
    for art in soup.find_all("article"):
        aid = art.get("id", "")
        if not aid.startswith("comment-"):
            continue
        content = art.select_one(".post-content")
        if content is None:
            continue
        user = art.select_one(".post-username")
        group = art.select_one(".post-group")
        tm = art.find("time")
        num = art.select_one(".post-number-link")
        images = [absolute(i.get("src")) for i in content.find_all("img") if i.get("src") and "/uploads/emoticons" not in i.get("src")]
        attach = [absolute(a.get("href")) for a in content.find_all("a") if "attachment.php" in (a.get("href") or "")]
        quotes = []
        for bq in content.find_all("blockquote"):
            if bq.attrs is None:
                continue  # nested quote already removed with its parent
            quotes.append(bq.get_text(" ", strip=True)[:2000])
            bq.decompose()
        out.append({"page": page, "comment_id": aid.replace("comment-", ""),
                    "num": (num.get_text(strip=True).lstrip("#").strip() if num else ""),
                    "author": user.get_text(strip=True) if user else "?",
                    "group": group.get_text(strip=True) if group else "",
                    "datetime": tm.get("datetime", "") if tm else "",
                    "text": content.get_text("\n", strip=True), "quotes": quotes,
                    "images": images, "attachments": attach})
    return out


def parse_range(s: str) -> list:
    a, b = s.split("-")
    return list(range(int(a), int(b) + 1))


def fetch_pages(pages: list, out: str) -> None:
    done = set()
    if os.path.exists(out):
        with open(out, encoding="utf-8") as f:
            for line in f:
                try:
                    done.add(json.loads(line)["page"])
                except (ValueError, KeyError):
                    pass
    todo = [p for p in pages if p not in done]
    print("pages %d-%d, have %d, to fetch %d" % (pages[0], pages[-1], len(set(pages) & done), len(todo)), flush=True)
    for i, p in enumerate(todo, 1):
        posts = parse_posts(get(page_url(p)), p)
        if not posts:
            print("  page %d: 0 posts - the markup changed again or the page is past the end; stop" % p, flush=True)
            sys.exit(2)
        with open(out, "a", encoding="utf-8") as f:
            for x in posts:
                f.write(json.dumps(x, ensure_ascii=False) + "\n")
        print("  [%d/%d] page %d: %d posts, %d images" % (i, len(todo), p, len(posts), sum(len(x["images"]) for x in posts)), flush=True)
        time.sleep(PAUSE)


def media_name(url: str) -> str:
    base = re.sub(r"[^A-Za-z0-9._-]", "_", url.rsplit("/", 1)[-1])[:80]
    return hashlib.sha1(url.encode()).hexdigest()[:10] + "_" + base


def fetch_images(src: str, folder: str, pages: list) -> None:
    os.makedirs(folder, exist_ok=True)
    urls = []
    with open(src, encoding="utf-8") as f:
        for line in f:
            x = json.loads(line)
            if x["page"] in pages:
                urls += [u for u in x["images"] if u not in urls]
    have = set(os.listdir(folder))
    todo = [u for u in urls if media_name(u) not in have]
    print("images %d, have %d, to fetch %d" % (len(urls), len(urls) - len(todo), len(todo)), flush=True)
    total = 0
    for i, u in enumerate(todo, 1):
        try:
            data = get(u, binary=True)
        except Exception as e:  # noqa: BLE001 - one dead image must not stop the archive
            print("  FAIL %s: %s" % (u, e), flush=True)
            continue
        with open(os.path.join(folder, media_name(u)), "wb") as f:
            f.write(data)
        total += len(data)
        if i % 50 == 0:
            print("  [%d/%d] %.1f MB" % (i, len(todo), total / 1e6), flush=True)
        time.sleep(0.5)
    print("done, %.1f MB" % (total / 1e6), flush=True)


SAMPLE = """<html><body>
<article id="comment-100001298" class="panel"><aside class="post-author"><a class="post-username" href="/profile/1-a/">alextron</a>
<div class="post-group">Users</div></aside><div><time datetime="2026-09-30T11:56:03.166Z">x</time>
<a class="post-number-link"># 19858</a><div class="post-content text-[15px]"><blockquote><p>quoted words</p></blockquote>
<p>own words</p><img src="/api/media/mv0rx0t4_5179e5530df9ddf7.png"/><img src="/uploads/emoticons/smile.png"/>
<a href="/applications/core/interface/file/attachment.php?id=1&amp;key=k">set.zip</a></div></div></article>
<article id="elComment_1"><div class="post-content">old engine, must be skipped</div></article>
</body></html>"""


def self_test() -> int:
    p = parse_posts(SAMPLE, 788)
    assert len(p) == 1, p
    x = p[0]
    assert x["comment_id"] == "100001298" and x["num"] == "19858" and x["author"] == "alextron" and x["group"] == "Users", x
    assert x["datetime"].startswith("2026-09-30") and x["text"] == "own words" + chr(10) + "set.zip" and x["quotes"] == ["quoted words"], x
    assert x["images"] == [SITE + "/api/media/mv0rx0t4_5179e5530df9ddf7.png"], x["images"]
    assert len(x["attachments"]) == 1 and x["attachments"][0].startswith(SITE + "/applications/"), x
    assert parse_range("550-552") == [550, 551, 552]
    assert media_name(SITE + "/api/media/a b.png").endswith("_a_b.png")
    print("self-test: OK")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--pages", default="550-788")
    ap.add_argument("--out", default=OUT)
    ap.add_argument("--images", help="download the images of --pages into this folder")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args()
    if a.self_test:
        return self_test()
    pages = parse_range(a.pages)
    if a.images:
        fetch_images(a.out, a.images, set(pages))
    else:
        fetch_pages(pages, a.out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
