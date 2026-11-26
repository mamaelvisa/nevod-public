# -*- coding: utf-8 -*-
"""Read the Setka thread on tlap.club (pages 550..788, layer knowledge/raw/posts_v2.jsonl from
scripts/fetch_tlap_thread2.py, images in a media folder) with Claude through the OPERATOR'S OWN API credit
(not the session's limits), page by page, then one synthesis against our own course (docs/FINDINGS.md and the
July distillation knowledge/tlap_thread_distillation.md).

Operator, chat 08.11.2026: key in Desktop/777.txt, library allowed, ceiling 'decide yourself' (balance ~200).
Ceiling chosen: 60 USD for the whole job; the pilot is capped at 2 USD. The key is read from the file and
handed to the client - never printed, logged or copied anywhere.

Stages:
  --pilot PAGES      synchronous calls on a few pages; prints tokens and dollars per page
  --submit PAGES     one Message Batch for the pages not yet carded (50% price); refuses when the estimate
                     from the pilot's dollars per page exceeds the ceiling
  --collect          fetches the batch results into the cards folder
  --synth            one streamed call over all cards + FINDINGS + the July distillation -> the report
  --cost             what was spent so far (from the saved usage of every call)
  --self-test        offline: page assembly, image filter, cost arithmetic

Output: cards logs/tlap/cards/page_NNN.md (+ usage json), report docs/reports/TLAP_2026_digest.md.
"""
import argparse
import base64
import io
import json
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
POSTS = os.path.join(ROOT, "knowledge", "raw", "posts_v2.jsonl")
MEDIA = "D:/tlap_media"
WORK = os.path.join(ROOT, "logs", "tlap")
CARDS = os.path.join(WORK, "cards")
LEDGER = os.path.join(WORK, "spend.jsonl")
REPORT = os.path.join(ROOT, "docs", "reports", "TLAP_2026_digest.md")
KEY_FILE = os.path.join(os.path.expanduser("~"), "Desktop", "777.txt")
MODEL = "claude-opus-5-5"
PRICE_IN, PRICE_OUT = 4.0, 20.0          # USD per 1M tokens, claude-opus-5-5 (skill table cached 2026-10-06)
CACHE_READ, CACHE_WRITE = 0.20, 5.0      # cache read per the skill; write = 1.25 x input (5-minute TTL)
BATCH = 0.5
CEILING_TOTAL, CEILING_PILOT = 75.0, 2.0      # raised from 60 after the pilot: 0.15 USD a page in batch plus a chunked synthesis
MIN_IMG, MAX_IMG = 6_000, 4_500_000      # bytes: below = smileys/icons, above = API refuses (5 MB base64)
MAX_IMGS_PER_PAGE = 20
SUBMIT_CHUNK = 10       # pages per batch: one POST of all 237 pages with images died on the wire (09.11)
QUOTE_CHARS = 300

SYSTEM = """You read one page of a Russian-language forum thread (tlap.club, topic 2738) about the MT4/MT5 grid
expert advisor "EA Setka" (and its mods): its authors (Qj - the coder, Старик - the moderator and author of the
methodology), set-file builders and traders who run it on live accounts. Our side: a research team that cloned
Setka v1.43 in Python for exact backtesting and runs it live on 7 currency pairs; we need what this community
KNOWS that we may not.

Write a card for the page in RUSSIAN, terse, no filler, only what the page actually says. Sections (omit an
empty one; write "ничего существенного" if the whole page is chatter):
1. НАСТРОЙКИ И СЕТЫ - concrete parameters and values, pair, broker, account type, version; who proposes them.
2. РЕЗУЛЬТАТЫ - live or tester, period, deposit, profit, drawdown, stop-outs, hanging grids, with the numbers.
3. ПОДХОДЫ И ИДЕИ - mechanics, rules of thumb, portfolio/basket ideas, swaps, brokers, closing/hedging,
   filters, risk sizing, anything that is a claim about how to trade it better.
4. ПРОБЛЕМЫ И ИНЦИДЕНТЫ - what went wrong, with dates and the market event if named.
5. СПОРЫ И ПОЗИЦИЯ СТАРИКА - disagreements, and Старик's own verdicts (he is the canon of the thread).
6. КАРТИНКИ - for each image that carries information (tables, tester reports, charts, settings windows):
   what it shows and the numbers in it; skip memes and decorative images in one line.
Every item ends with its source as [#номер автор дата]. Mark a number you read off an image as (с картинки).
Do not invent, do not generalise beyond the page, do not give trading advice of your own."""


def load_key() -> str:
    with io.open(KEY_FILE, encoding="utf-8") as f:
        k = f.read().strip()
    if not k.startswith("sk-"):
        sys.exit("key file does not look like an API key (content not shown)")
    return k


def client():
    import anthropic
    return anthropic.Anthropic(api_key=load_key(), max_retries=4)


def posts_by_page(src: str = POSTS) -> dict:
    out = {}
    with io.open(src, encoding="utf-8") as f:
        for line in f:
            x = json.loads(line)
            out.setdefault(x["page"], []).append(x)
    return out


def media_name(url: str) -> str:
    sys.path.insert(0, os.path.join(ROOT, "scripts"))
    import fetch_tlap_thread2 as F
    return F.media_name(url)


def mime(path: str):
    with open(path, "rb") as f:
        head = f.read(12)
    if head.startswith(b"\x89PNG"):
        return "image/png"
    if head[:3] == b"\xff\xd8\xff":
        return "image/jpeg"
    if head[:4] == b"GIF8":
        return "image/gif"
    if head[:4] == b"RIFF" and head[8:12] == b"WEBP":
        return "image/webp"
    return None


def page_content(page: int, posts: list, media: str = MEDIA) -> tuple:
    """User content blocks for one page: the posts as text, then each usable image tagged with its post."""
    lines, imgs, seen = ["СТРАНИЦА %d" % page], [], set()
    for p in posts:
        lines.append("\n---- [#%s %s %s] (%s)" % (p.get("num", ""), p["author"], p["datetime"][:10], p.get("group", "")))
        for q in p["quotes"]:
            lines.append("  > цитата: " + q[:QUOTE_CHARS].replace("\n", " "))
        lines.append(p["text"])
        for u in p["images"]:
            fp = os.path.join(media, media_name(u))
            if u in seen or not os.path.exists(fp):
                continue
            seen.add(u)
            size = os.path.getsize(fp)
            mt = mime(fp)
            if mt is None or size < MIN_IMG or size > MAX_IMG or len(imgs) >= MAX_IMGS_PER_PAGE:
                continue
            imgs.append((p.get("num", ""), p["author"], fp, mt))
            lines.append("  [картинка %d к этому посту]" % len(imgs))
    blocks = [{"type": "text", "text": "\n".join(lines)}]
    for i, (num, author, fp, mt) in enumerate(imgs, 1):
        with open(fp, "rb") as f:
            data = base64.standard_b64encode(f.read()).decode("ascii")
        blocks.append({"type": "text", "text": "картинка %d, пост #%s %s:" % (i, num, author)})
        blocks.append({"type": "image", "source": {"type": "base64", "media_type": mt, "data": data}})
    return blocks, len(imgs)


def params(page: int, posts: list) -> dict:
    blocks, _ = page_content(page, posts)
    return {"model": MODEL, "max_tokens": 14000,  # 8000 cut page 787 in the pilot
            "system": [{"type": "text", "text": SYSTEM, "cache_control": {"type": "ephemeral"}}],
            "output_config": {"effort": "medium"},
            "messages": [{"role": "user", "content": blocks}]}


def dollars(u: dict, batch: bool) -> float:
    d = (u.get("input_tokens", 0) * PRICE_IN + u.get("output_tokens", 0) * PRICE_OUT
         + u.get("cache_read_input_tokens", 0) * CACHE_READ + u.get("cache_creation_input_tokens", 0) * CACHE_WRITE) / 1e6
    return d * (BATCH if batch else 1.0)


def spent() -> float:
    if not os.path.exists(LEDGER):
        return 0.0
    with io.open(LEDGER, encoding="utf-8") as f:
        return sum(json.loads(l)["usd"] for l in f if l.strip())


def record(kind: str, page, usage: dict, batch: bool) -> float:
    os.makedirs(WORK, exist_ok=True)
    usd = dollars(usage, batch)
    with io.open(LEDGER, "a", encoding="utf-8") as f:
        f.write(json.dumps({"t": time.strftime("%Y-%m-%d %H:%M:%S"), "kind": kind, "page": page, "usage": usage, "usd": usd}) + "\n")
    return usd


def usage_dict(u) -> dict:
    return {k: getattr(u, k, 0) or 0 for k in ("input_tokens", "output_tokens", "cache_read_input_tokens", "cache_creation_input_tokens")}


def text_of(msg) -> str:
    return "\n".join(b.text for b in msg.content if b.type == "text")


def save_card(page: int, text: str, stop: str) -> None:
    os.makedirs(CARDS, exist_ok=True)
    with io.open(os.path.join(CARDS, "page_%03d.md" % page), "w", encoding="utf-8") as f:
        f.write("# Страница %d\n\n%s\n" % (page, text if stop != "refusal" else "(модель отказалась: refusal)"))


def parse_pages(s: str) -> list:
    out = []
    for part in s.split(","):
        a, _, b = part.partition("-")
        out += list(range(int(a), int(b or a) + 1))
    return out


def pilot(pages: list) -> None:
    by = posts_by_page()
    c = client()
    for pg in pages:
        if spent() >= CEILING_PILOT:
            print("pilot ceiling %.2f USD reached" % CEILING_PILOT)
            return
        p = params(pg, by[pg])
        nimg = sum(1 for b in p["messages"][0]["content"] if b["type"] == "image")
        t0 = time.time()
        msg = c.messages.create(**p)
        u = usage_dict(msg.usage)
        usd = record("pilot", pg, u, batch=False)
        save_card(pg, text_of(msg), msg.stop_reason)
        print("page %d: %d posts, %d images, in %d / out %d / cache r %d w %d tokens, %.3f USD (batch would be %.3f), stop %s, %.0f s"
              % (pg, len(by[pg]), nimg, u["input_tokens"], u["output_tokens"], u["cache_read_input_tokens"],
                 u["cache_creation_input_tokens"], usd, usd * BATCH, msg.stop_reason, time.time() - t0), flush=True)
    print("spent so far %.2f USD" % spent())


def per_page_estimate() -> float:
    with io.open(LEDGER, encoding="utf-8") as f:
        rows = [json.loads(l) for l in f if l.strip()]
    pil = [r for r in rows if r["kind"] == "pilot"]
    if not pil:
        sys.exit("no pilot yet: run --pilot first")
    return sum(dollars(r["usage"], batch=True) for r in pil) / len(pil)


def submit(pages: list) -> None:
    from anthropic.types.message_create_params import MessageCreateParamsNonStreaming
    from anthropic.types.messages.batch_create_params import Request
    by = posts_by_page()
    todo = [p for p in pages if p in by and not os.path.exists(os.path.join(CARDS, "page_%03d.md" % p))]
    est = per_page_estimate() * len(todo) * 1.3
    print("pages to card %d, estimate %.2f USD (pilot rate x 1.3), spent %.2f, ceiling %.2f" % (len(todo), est, spent(), CEILING_TOTAL))
    if spent() + est + 5.0 > CEILING_TOTAL:
        sys.exit("refused: the estimate plus 5 USD for the synthesis exceeds the ceiling")
    # One POST with all pages and their images is hundreds of MB and dies on the wire (09.11: APIConnectionError
    # on 237 pages); submit in small batches, each recorded as soon as it is accepted, so a failure mid-way
    # costs only the unsent remainder (a rerun skips pages already recorded in batches.jsonl).
    os.makedirs(WORK, exist_ok=True)
    sent = set()
    bpath = os.path.join(WORK, "batches.jsonl")
    if os.path.exists(bpath):
        with io.open(bpath, encoding="utf-8") as f:
            for l in f:
                if l.strip():
                    sent.update(json.loads(l)["pages"])
    todo = [p for p in todo if p not in sent]
    c = client()
    for i in range(0, len(todo), SUBMIT_CHUNK):
        part = todo[i:i + SUBMIT_CHUNK]
        reqs = [Request(custom_id="page-%d" % p, params=MessageCreateParamsNonStreaming(**params(p, by[p]))) for p in part]
        b = c.messages.batches.create(requests=reqs)
        with io.open(bpath, "a", encoding="utf-8") as f:
            f.write(json.dumps({"id": b.id, "pages": part, "t": time.strftime("%Y-%m-%d %H:%M:%S")}) + "\n")
        print("batch %s submitted, pages %d-%d (%d requests), status %s" % (b.id, part[0], part[-1], len(reqs), b.processing_status), flush=True)


def collect() -> None:
    c = client()
    with io.open(os.path.join(WORK, "batches.jsonl"), encoding="utf-8") as f:
        batches = [json.loads(l) for l in f if l.strip()]
    for bt in batches:
        b = c.messages.batches.retrieve(bt["id"])
        rc = b.request_counts
        print("batch %s: %s, ok %d, err %d, processing %d" % (bt["id"], b.processing_status, rc.succeeded, rc.errored, rc.processing))
        if b.processing_status != "ended":
            continue
        for r in c.messages.batches.results(bt["id"]):
            pg = int(r.custom_id.split("-")[1])
            if os.path.exists(os.path.join(CARDS, "page_%03d.md" % pg)):
                continue
            if r.result.type == "succeeded":
                m = r.result.message
                record("batch", pg, usage_dict(m.usage), batch=True)
                save_card(pg, text_of(m), m.stop_reason)
            else:
                print("  page %d: %s" % (pg, r.result.type))
    print("spent so far %.2f USD" % spent())


SYNTH = """Ниже - карточки страниц 550-788 форумной ветки tlap.club о советнике EA Setka (2019-2026), затем наш
собственный свод измеренного (docs/FINDINGS.md - каждый пункт оплачен прогонами на тиковой истории) и июльская
выжимка той же ветки (knowledge/tlap_thread_distillation.md, она читала эти страницы выборкой).

Напиши по-русски отчёт для оператора проекта, простым языком, с источником [#номер автор дата] у каждого
утверждения форума и с номером нашего вывода (T-xxx) там, где сверяешь:
1. ЧТО НОВОГО ДЛЯ НАС - идеи, механики, настройки, факты о брокерах и рынке, которых нет ни в нашем своде,
   ни в июльской выжимке. Для каждой - насколько её можно проверить нашим тестером и чего это стоит.
2. ГДЕ ФОРУМ И МЫ СОГЛАСНЫ - коротко, только самое важное.
3. ГДЕ ФОРУМ ПРОТИВОРЕЧИТ НАШИМ ИЗМЕРЕНИЯМ - кто прав и почему (у нас тиковая проверка, у них часто один счёт).
4. ЧТО ФОРУМ ЗНАЕТ О ЖИВОЙ ТОРГОВЛЕ, чего бэктест не видит (проскальзывание, брокеры, свопы, перезапуски, VPS).
5. УШЛИ ЛИ МЫ ВПЕРЁД ИЛИ СВЕРНУЛИ НЕ ТУДА - честная оценка курса по сравнению с сообществом.
6. СПИСОК ПРОВЕРОК - до 10 конкретных опытов на нашем тестере, по убыванию ожидаемой пользы.
Не придумывай; если в карточках чего-то нет - так и скажи."""


CHUNK = """Ниже - карточки подряд идущих страниц форумной ветки tlap.club о советнике EA Setka. Сведи их в
конспект по-русски для дальнейшего сравнения с нашим проектом: сгруппируй по темам (настройки и сеты; результаты
живых счетов и тестов с цифрами; подходы и идеи; проблемы и инциденты с датами; споры и позиция Старика; брокеры,
свопы, условия). Сохраняй цифры и источник [#номер автор дата] у каждого пункта, сливай повторы, выбрасывай
болтовню. Не обобщай сверх написанного. ОБЪЁМ ЖЁСТКО: не больше 15 000 знаков на весь конспект - оставляй
только пункты с цифрой, правилом бота, инцидентом с датой, условием брокера или позицией Старика; остальное выбрасывай."""
CHUNK_PAGES = 40


def _digest_part(c, part: list) -> list:
    """One chunk of cards -> [(name, text)]. A chunk whose digest stops at max_tokens is cut, not finished (09.11: the
    last 39 pages lost their tail), so it is redone as two halves; the truncated file is kept as *.cut for the record."""
    name = os.path.join(WORK, "chunks", "%s_%s.md" % (part[0][5:8], part[-1][5:8]))
    if not os.path.exists(name) and os.path.exists(name + ".cut") and len(part) > 1:
        h = len(part) // 2      # cut before: its halves stand in for it, without paying for it again
        return _digest_part(c, part[:h]) + _digest_part(c, part[h:])
    if not os.path.exists(name):
        if spent() + 3.0 > CEILING_TOTAL:
            sys.exit("refused: chunk digest would cross the ceiling")
        cards = "\n\n".join(io.open(os.path.join(CARDS, f), encoding="utf-8").read() for f in part)
        with c.messages.stream(model=MODEL, max_tokens=64000, output_config={"effort": "low"},
                               messages=[{"role": "user", "content": [{"type": "text", "text": cards},
                                                                      {"type": "text", "text": CHUNK}]}]) as s:
            m = s.get_final_message()
        usd = record("chunk", part[0], usage_dict(m.usage), batch=False)
        print("chunk %s: %.2f USD, stop %s" % (os.path.basename(name), usd, m.stop_reason), flush=True)
        if m.stop_reason == "max_tokens" and len(part) > 1:
            with io.open(name + ".cut", "w", encoding="utf-8") as f:
                f.write(text_of(m))
            h = len(part) // 2
            return _digest_part(c, part[:h]) + _digest_part(c, part[h:])
        with io.open(name, "w", encoding="utf-8") as f:
            f.write(text_of(m))
    with io.open(name, encoding="utf-8") as f:
        return [(os.path.basename(name), f.read())]


def chunk_digests(c, files: list) -> list:
    os.makedirs(os.path.join(WORK, "chunks"), exist_ok=True)
    out = []
    for i in range(0, len(files), CHUNK_PAGES):
        part = files[i:i + CHUNK_PAGES]
        name = os.path.join(WORK, "chunks", "%s_%s.md" % (part[0][5:8], part[-1][5:8]))
        if os.path.exists(name + ".cut") and not os.path.exists(name):
            h = len(part) // 2      # this chunk was cut before: its halves stand in for it
            out += _digest_part(c, part[:h]) + _digest_part(c, part[h:])
        else:
            out += _digest_part(c, part)
    return out


def synth() -> None:
    files = sorted(f for f in os.listdir(CARDS) if f.startswith("page_"))
    fnd = io.open(os.path.join(ROOT, "docs", "FINDINGS.md"), encoding="utf-8").read()
    dist = io.open(os.path.join(ROOT, "knowledge", "tlap_thread_distillation.md"), encoding="utf-8").read()
    c = client()
    digests = chunk_digests(c, files)
    if spent() + 6.0 > CEILING_TOTAL:
        sys.exit("refused: synthesis would cross the ceiling")
    cards = "\n\n".join("=== СТРАНИЦЫ %s ===\n%s" % (n[:-3].replace("_", "-"), d) for n, d in digests)
    content = [{"type": "text", "text": "=== КОНСПЕКТЫ КАРТОЧЕК (%d страниц) ===\n\n%s" % (len(files), cards)},
               {"type": "text", "text": "=== НАШ СВОД docs/FINDINGS.md ===\n\n" + fnd},
               {"type": "text", "text": "=== ИЮЛЬСКАЯ ВЫЖИМКА ===\n\n" + dist},
               {"type": "text", "text": SYNTH}]
    with c.messages.stream(model=MODEL, max_tokens=48000, output_config={"effort": "high"},
                           messages=[{"role": "user", "content": content}]) as s:
        msg = s.get_final_message()
    usd = record("synth", None, usage_dict(msg.usage), batch=False)
    with io.open(REPORT, "w", encoding="utf-8") as f:
        f.write("# Ветка tlap.club 2738, страницы 550-788: что нового для Nevod\n\n"
                "ПРОИСХОЖДЕНИЕ: scripts/tlap_digest.py --synth, %s (время по часам машины), модель %s, %d карточек logs/tlap/cards, "
                "сводка против docs/FINDINGS.md и knowledge/tlap_thread_distillation.md; оплачено кредитом API оператора.\n\n%s\n"
                % (time.strftime("%Y-%m-%d %H:%M"), MODEL, len(files), text_of(msg)))
    print("report %s, stop %s, %.2f USD, total %.2f USD" % (REPORT, msg.stop_reason, usd, spent()))


def self_test() -> int:
    import tempfile
    d = tempfile.mkdtemp()
    sys.path.insert(0, os.path.join(ROOT, "scripts"))
    png = b"\x89PNG\r\n\x1a\n" + b"0" * 7000
    u_big, u_small = "https://tlap.club/api/media/big.png", "https://tlap.club/api/media/s.png"
    open(os.path.join(d, media_name(u_big)), "wb").write(png)
    open(os.path.join(d, media_name(u_small)), "wb").write(png[:100])
    posts = [{"num": "1", "author": "A", "datetime": "2026-09-30T00:00Z", "group": "g", "text": "hello",
              "quotes": ["q" * 500], "images": [u_big, u_small, u_big]}]
    blocks, n = page_content(788, posts, media=d)
    assert n == 1, n                                       # small one filtered, duplicate dropped
    assert blocks[0]["text"].count("q") == QUOTE_CHARS, "quote cut"
    assert [b["type"] for b in blocks] == ["text", "text", "image"], blocks
    u = {"input_tokens": 1_000_000, "output_tokens": 100_000, "cache_read_input_tokens": 0, "cache_creation_input_tokens": 0}
    assert abs(dollars(u, batch=False) - 6.0) < 1e-9 and abs(dollars(u, batch=True) - 3.0) < 1e-9
    assert parse_pages("550-552,600") == [550, 551, 552, 600]
    print("self-test: OK")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--pilot")
    ap.add_argument("--submit")
    ap.add_argument("--collect", action="store_true")
    ap.add_argument("--synth", action="store_true")
    ap.add_argument("--cost", action="store_true")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args()
    if a.self_test:
        return self_test()
    if a.pilot:
        pilot(parse_pages(a.pilot))
    elif a.submit:
        submit(parse_pages(a.submit))
    elif a.collect:
        collect()
    elif a.synth:
        synth()
    else:
        print("spent %.2f USD of the %.0f ceiling" % (spent(), CEILING_TOTAL))
    return 0


if __name__ == "__main__":
    sys.exit(main())
