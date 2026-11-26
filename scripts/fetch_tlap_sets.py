# -*- coding: utf-8 -*-
"""Fetch the community .set files for the Setka thread from tlap.club
(topic 2738) into sets_tlap_2738/ - for studying which parameter regions
the community actually traded.

2026-07-15 rewrite: the old version scraped a Vue SPA's /theme_set_get
JSON API with a forum login (IPS 4.x form). The site has since been
rebuilt (server-rendered React/Next.js, no more /theme_set_get endpoint,
login form has no discoverable CSRF field - confirmed dead end) - this
version scrapes the current paginated HTML table at
/theme_files_view/<topic_id>/?page=N instead. Also confirmed live
(2026-07-15): file downloads need NO login at all (a plain unauthenticated
GET on the /uploads/... link returns the real file, verified against a
real .set's content) - this version drops all credential handling
entirely, nothing to leak, nothing to configure.

Also pulls .set files out of zip/rar/7z archives (user request, same day:
"иногда пользователи выкладывали сеты в архиве, тоже забирай из архивов") -
a real fraction of this thread's uploads (measured: ~20% of a 10-page
sample was zip/rar/7z, vs ~5% raw .set) are archives, often several sets
bundled together. Extraction shells out to the real 7-Zip/WinRAR installs
already on this box (C:\\Program Files\\7-Zip\\7z.exe,
C:\\Program Files\\WinRAR\\UnRAR.exe) rather than adding a pip dependency -
neither `rarfile` nor `py7zr` is installed, and `rarfile` still needs an
external unrar binary to do anything anyway. Multi-part split archives
(.001/.002/.003 - a handful of these exist in the thread) are skipped, not
reassembled - rare enough (1-2 in a 10-page sample) that the complexity of
matching every part before extracting isn't worth it here."""
import json
import os
import random
import re
import shutil
import subprocess
import tempfile
import time

import requests

TOPIC_ID = 2738
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "sets_tlap_2738")
ARCHIVE_DIR = os.path.join(OUT, "_archives")  # raw archives kept for provenance
os.makedirs(OUT, exist_ok=True)
os.makedirs(ARCHIVE_DIR, exist_ok=True)

_BASE = "https://tlap.club"
# 2026-07-15 fix: was one big DOTALL regex spanning id->name->author->type
# across the whole row - a row with NO author link (old/anonymized
# uploads, e.g. 2018-era entries render <span>-</span> instead of
# <a href="/profile/...">, confirmed live on page 100) made the WHOLE
# match fail, silently dropping the entire row (not just the author) -
# real files were being lost, not just mis-attributed. Now: split into
# per-<tr> chunks first, then parse each row's own fields independently
# so a missing author can't also swallow the id/name/type of that row or
# bleed into a neighboring row.
_ROW_TR_RE = re.compile(r'<tr class="hover:bg-\[var\(--panel-hover\)\]/40">(.*?)</tr>', re.DOTALL)
_ROW_ID_RE = re.compile(r'<td class="px-4 py-3 text-\[var\(--muted\)\]">(\d+)</td>')
_ROW_NAME_RE = re.compile(r'<a href="([^"]+)"[^>]*download="">([^<]+)</a>')
_ROW_AUTHOR_RE = re.compile(r'<a class="[^"]*" href="/profile/(\d+)-[^"]*/">([^<]+)</a>')
_ROW_TYPE_RE = re.compile(r'<span class="rounded bg-\[var\(--bg-elevated\)\][^"]*">([^<]+)</span>')
_ARCHIVE_TYPES = {"zip", "rar", "7z"}
_7Z_EXE = r"C:\Program Files\7-Zip\7z.exe"
_UNRAR_EXE = r"C:\Program Files\WinRAR\UnRAR.exe"


def _safe(s: str) -> str:
    return re.sub(r"[^\w.\-]+", "_", s)


def _tagged_name(file_id: str, author: str, name: str) -> str:
    # 2026-07-15, user request: tag every filename with its forum author -
    # skip if the author's name is already a (case-insensitive) substring
    # of the original filename, so a file like "Author_v3.set" doesn't
    # become "Author_Author_v3.set".
    name = _safe(name)
    author = _safe(author)
    return f"{file_id}_{name}" if author.lower() in name.lower() else f"{file_id}_{author}_{name}"


def _parse_rows(html: str) -> list[dict]:
    rows = []
    for tr in _ROW_TR_RE.finditer(html):
        chunk = tr.group(1)
        id_m = _ROW_ID_RE.search(chunk)
        name_m = _ROW_NAME_RE.search(chunk)
        type_m = _ROW_TYPE_RE.search(chunk)
        if not (id_m and name_m and type_m):
            continue  # a genuinely malformed row (not just missing author) - skip, don't guess
        author_m = _ROW_AUTHOR_RE.search(chunk)
        rows.append({
            "id": id_m.group(1), "href": name_m.group(1), "name": name_m.group(2),
            "author": author_m.group(2) if author_m else "unknown",
            "author_id": author_m.group(1) if author_m else None,
            "type": type_m.group(1).strip().lower(),
        })
    return rows


def _fetch_page(session: requests.Session, page: int) -> str:
    r = session.get(f"{_BASE}/theme_files_view/{TOPIC_ID}/", params={"page": page}, timeout=30)
    r.raise_for_status()
    return r.text


def _extract_archive(archive_path: str, dest_dir: str) -> bool:
    """True on success. Tries 7z first (handles zip/7z and most rar), falls
    back to UnRAR.exe for .rar specifically (7z's rar support depends on
    compression version) - both are real installs already on this box, not
    new dependencies."""
    if os.path.isfile(_7Z_EXE):
        r = subprocess.run([_7Z_EXE, "x", f"-o{dest_dir}", "-y", archive_path],
                            capture_output=True, timeout=120)
        if r.returncode == 0:
            return True
    if archive_path.lower().endswith(".rar") and os.path.isfile(_UNRAR_EXE):
        r = subprocess.run([_UNRAR_EXE, "x", "-y", archive_path, dest_dir + os.sep],
                            capture_output=True, timeout=120)
        return r.returncode == 0
    return False


def _harvest_sets_from_archive(session: requests.Session, file_id: str, v: dict) -> int:
    """Downloads one archive, extracts it, copies out every .set found
    (recursively - community rars often nest a folder), tags each with
    THIS archive's author (the archive's own uploader, not any per-file
    metadata inside it - archives don't carry that). Returns count added."""
    raw_name = v["name"]
    archive_path = os.path.join(ARCHIVE_DIR, f"{file_id}_{_safe(v['author'])}_{_safe(raw_name)}")
    if not os.path.exists(archive_path):
        r = session.get(_BASE + v["href"], timeout=30)
        r.raise_for_status()
        with open(archive_path, "wb") as f:
            f.write(r.content)

    with tempfile.TemporaryDirectory(prefix="tlap_extract_") as tmp:
        if not _extract_archive(archive_path, tmp):
            print(f"  ARCHIVE EXTRACT FAILED: {raw_name}", flush=True)
            return 0
        added = 0
        for root, _dirs, files in os.walk(tmp):
            for fn in files:
                if not fn.lower().endswith(".set"):
                    continue
                dest = os.path.join(OUT, _tagged_name(file_id, v["author"], fn))
                if os.path.exists(dest):
                    continue
                shutil.copy2(os.path.join(root, fn), dest)
                added += 1
        return added


def main() -> None:
    session = requests.Session()
    session.headers.update({"User-Agent": "Mozilla/5.0"})

    first_html = _fetch_page(session, 1)
    # the "page X of Y" label's own Cyrillic wrapping text comes back
    # mojibake'd from this site for a plain requests.Session (some locale/
    # header quirk never tracked down - the DIGITS themselves are fine,
    # only the words around them break), so anchor purely on the HTML
    # comments either side of each number instead of the Cyrillic words.
    m = re.search(r"<!-- -->(\d+)<!-- -->[^<]*<!-- -->(\d+)</span>", first_html)
    total_pages = int(m.group(2)) if m else 1
    print(f"topic {TOPIC_ID}: {total_pages} listing pages", flush=True)

    all_rows: dict[str, dict] = {row["id"]: row for row in _parse_rows(first_html)}
    for page in range(2, total_pages + 1):
        time.sleep(0.6 + random.uniform(0, 0.4))  # be polite - not bombing the forum's server
        for row in _parse_rows(_fetch_page(session, page)):
            all_rows[row["id"]] = row
        if page % 20 == 0 or page == total_pages:
            print(f"  listed {page}/{total_pages} pages, {len(all_rows)} files so far", flush=True)

    sets = {k: v for k, v in all_rows.items() if v["type"] == "set" or v["name"].lower().endswith(".set")}
    archives = {k: v for k, v in all_rows.items()
                if v["type"] in _ARCHIVE_TYPES or re.search(r"\.(zip|rar|7z)$", v["name"], re.I)}
    print(f"catalog: {len(all_rows)} files total, {len(sets)} .set, {len(archives)} archives", flush=True)

    with open(os.path.join(OUT, "_index.json"), "w", encoding="utf-8") as f:
        json.dump({"sets": sets, "archives": archives}, f, ensure_ascii=False, indent=1)

    ok = err = 0
    for file_id, v in sorted(sets.items(), key=lambda kv: int(kv[0])):
        path = os.path.join(OUT, _tagged_name(file_id, v["author"], v["name"]))
        if os.path.exists(path):
            ok += 1
            continue
        try:
            r = session.get(_BASE + v["href"], timeout=30)
            r.raise_for_status()
            with open(path, "wb") as f:
                f.write(r.content)
            ok += 1
            time.sleep(1.0 + random.uniform(0, 0.8))  # be polite - not bombing the forum's server
        except Exception as e:  # noqa: BLE001
            err += 1
            print(f"  FAIL {v['name']}: {e}", flush=True)
        if (ok + err) % 50 == 0:
            print(f"  ... sets {ok + err}/{len(sets)}", flush=True)
    print(f"sets downloaded/present: {ok}, failed: {err} -> {OUT}", flush=True)

    arc_ok = arc_err = harvested = 0
    for file_id, v in sorted(archives.items(), key=lambda kv: int(kv[0])):
        try:
            added = _harvest_sets_from_archive(session, file_id, v)
            harvested += added
            arc_ok += 1
            time.sleep(1.0 + random.uniform(0, 0.8))  # be polite - not bombing the forum's server
        except Exception as e:  # noqa: BLE001
            arc_err += 1
            print(f"  ARCHIVE FAIL {v['name']}: {e}", flush=True)
        if (arc_ok + arc_err) % 20 == 0:
            print(f"  ... archives {arc_ok + arc_err}/{len(archives)}, {harvested} .set harvested so far", flush=True)

    print(f"archives processed: {arc_ok}, failed: {arc_err}, .set files harvested from them: {harvested}", flush=True)


if __name__ == "__main__":
    main()
