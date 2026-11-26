# -*- coding: utf-8 -*-
"""Stop hook: the ASCII-math rule finally gets a caller on the text that breaks it.

WHY. scripts/check_ascii_numbers.py has existed for a while and covers the whole
glyph class the rule names. It lints FILES. But its own docstring says where the
violations come from: "Python f-strings already emit ASCII; the violations come
from text typed by hand" - that is, from chat messages, which no linter ever saw.
The rule was broken on 2026-08-08 twice (whole tables of drawdowns and basket
sums) and again on 2026-08-10 with the multiplication sign, and every time it was
the operator who caught it, on a console that renders U+2212 as "?". This hook
closes the loop: the message is scanned BEFORE the turn ends, and a hit sends it
back to be rewritten.

This is the project's own diagnosis - "a tool that exists but nothing calls is
the SAME failure as no tool" - applied to the one surface scripts/ cannot reach.

The regex is IMPORTED from check_ascii_numbers, never restated. Two copies of a
rule in this project have already drifted apart (see procwatch/fleet on process
identification), and a second copy here would drift the same way: the glyph class
was widened once already, on 2026-08-10.

Escape hatch: a message containing `ascii:ok` is passed through, mirroring
review.py's convention. There are legitimate cases - quoting a document that
contains a typographic minus in a formula, for one - and a guard with no valve
gets disarmed wholesale instead of waived once.

    python -X utf8 scripts/claude_hooks/ascii_guard.py --self-test
"""
from __future__ import annotations

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
from _hookio import PROCEED, guarded, read_event, read_jsonl, refuse  # noqa: E402
from check_ascii_numbers import IN_NUMBER                             # noqa: E402

VALVE = "ascii:ok"
MAX_SHOWN = 6


def _blocks(content) -> list[dict]:
    if isinstance(content, list):
        return [b for b in content if isinstance(b, dict)]
    return []


def _is_human_turn(rec: dict) -> bool:
    """A real operator message, as opposed to a tool result.

    Tool results are also stored with type "user"; they carry tool_result
    blocks and no text. Treating them as turn boundaries would shrink the
    scanned window to whatever was said after the last tool call - i.e. it
    would silently stop checking most of a working turn.
    """
    if rec.get("type") != "user":
        return False
    content = (rec.get("message") or {}).get("content")
    if isinstance(content, str):
        return bool(content.strip())
    return any(b.get("type") == "text" for b in _blocks(content))


def turn_text(records: list[dict]) -> str:
    """Everything the agent SAID this turn - all assistant text since the last
    human message, not just the final block. Text emitted mid-turn reached the
    operator's console exactly the same way."""
    out: list[str] = []
    for rec in reversed(records):
        if _is_human_turn(rec):
            break
        if rec.get("type") != "assistant":
            continue
        for b in _blocks((rec.get("message") or {}).get("content")):
            if b.get("type") == "text" and isinstance(b.get("text"), str):
                out.append(b["text"])
    return "\n".join(reversed(out))


def offences(text: str) -> list[tuple[int, str]]:
    if VALVE in text:
        return []
    hits = []
    for i, line in enumerate(text.splitlines(), 1):
        if IN_NUMBER.search(line):
            hits.append((i, line.strip()))
    return hits


def _message(hits: list[tuple[int, str]]) -> str:
    head = (f"ОТКАЗ: не-ASCII матзнак вплотную к цифре, строк: {len(hits)}.\n"
            "Консоль оператора рисует такой знак как '?', и таблица с деньгами "
            "становится нечитаемой (CLAUDE.md, standing rule).\n"
            "Замени на ASCII: '-' вместо минуса U+2212, 'x' или '*' вместо знака "
            "умножения, '~' вместо 'примерно', '<=' / '>=' вместо неравенств, "
            "'+/-' вместо плюс-минус. Затем повтори ответ.\n")
    body = "\n".join(f"  строка {n}: {t[:160]}" for n, t in hits[:MAX_SHOWN])
    tail = ("" if len(hits) <= MAX_SHOWN
            else f"\n  ... и ещё {len(hits) - MAX_SHOWN}")
    valve = ("\nЕсли знак стоит в цитате и переписать его нельзя - добавь в "
             f"сообщение строку `{VALVE}` и объясни оператору, почему.")
    return head + body + tail + valve


def body() -> int:
    ev = read_event()
    # The harness re-runs the hook after a block; without this the pair
    # (refuse -> rewrite -> refuse) could loop on a message we cannot fix.
    if ev.get("stop_hook_active"):
        return PROCEED
    path = ev.get("transcript_path")
    if not path or not os.path.isfile(str(path)):
        return PROCEED
    hits = offences(turn_text(read_jsonl(str(path))))
    if not hits:
        return PROCEED
    return refuse(_message(hits))


def self_test() -> int:
    """Assertions about the ENABLED check, not about "it ran": the guard must
    fire on the exact shapes that got past the operator before, stay silent on
    the ones the linter deliberately tolerates, and read a turn the way the
    transcript actually stores one."""
    fires = [
        "просадка −2653 долларов",          # the 08.08 case, verbatim shape
        "капитальный пол 0.5×677",          # the 08.10 case
        "recF ≈ 3.01",
        "доход ≥ 1500",
        "± 5 пунктов",
    ]
    quiet = [
        "просадка -2653 долларов",
        "0.5x677, то есть примерно 338",
        "boundary - 15 mutators",                # punctuation dash, not a number
        "окно 17:26-17:35",
        "просадка −2653 долларов " + VALVE,  # the valve
    ]
    bad = 0
    for s in fires:
        if not offences(s):
            print(f"ПРОПУСК (должен был поймать): {s!r}")
            bad += 1
    for s in quiet:
        if offences(s):
            print(f"ЛОЖНОЕ СРАБАТЫВАНИЕ: {s!r}")
            bad += 1

    # a transcript shaped like the real one: tool results must NOT end the turn
    records = [
        {"type": "user", "message": {"content": [{"type": "text", "text": "посчитай"}]}},
        {"type": "assistant", "message": {"content": [
            {"type": "text", "text": "итог −2653"},
            {"type": "tool_use", "name": "Bash"}]}},
        {"type": "user", "message": {"content": [
            {"type": "tool_result", "content": "ok"}]}},
        {"type": "assistant", "message": {"content": [
            {"type": "text", "text": "готово"}]}},
    ]
    text = turn_text(records)
    if "−2653" not in text:
        print("ОТКАЗ: текст до вызова инструмента потерян - окно проверки "
              "обрезано результатом инструмента")
        bad += 1
    if not offences(text):
        print("ОТКАЗ: собранный текст хода не поймал нарушение")
        bad += 1

    print(f"проверок: {len(fires) + len(quiet) + 2}, провалов: {bad}")
    if bad:
        return 1
    print("ЧИСТО: ловит оба исторических случая, молчит на ASCII и на клапане, "
          "видит весь ход целиком.")
    return 0


if __name__ == "__main__":
    if "--self-test" in sys.argv:
        raise SystemExit(self_test())
    raise SystemExit(guarded(body))
