# -*- coding: utf-8 -*-
"""Audit of CLAUDE.md: every rule names its ENFORCER, or it is prose on a timer.

THE DISEASE (operator, 05.09): CLAUDE.md grows by one rule per incident;
each is justified, none are consolidated, some overlap. THE CURE is not to
delete rules but to move their teeth into code: a rule may stay prose only
when it cannot be turned into a check. This audit is the instrument that
keeps the file honest without anyone remembering to: for every `## Standing
rule` / `## Standing principle` section it lists the enforcers the text
names (scripts, hooks, tests), whether each exists, who calls it (preflight,
a hook, the scheduler, a test), and how old the rule is. A rule with no
existing enforcer older than GRACE_DAYS is red - turn it into code or move
it to the chronicle (INFRA_LESSONS). Valve: the literal `review:ok` inside
the section keeps a deliberately prose-only rule green.

Empirical policies (deposits, thresholds, slot prices) do not belong in
CLAUDE.md at all - they change with data and live in versioned tables
(fleet_policy.py, champion_judge.POLICY); this audit flags a section that
carries a bare threshold number next to the words "порог" / "депозит".

Usage:
    python -X utf8 scripts/claude_md_audit.py            # table + report
    python -X utf8 scripts/claude_md_audit.py --strict   # exit 1 on reds (for preflight)
"""
import argparse
import io
import os
import re
import subprocess
import sys
from datetime import datetime

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CLAUDE_MD = os.path.join(ROOT, "CLAUDE.md")
GRACE_DAYS = 30
# where a caller of an enforcer is allowed to live
CALLER_FILES = ["scripts/preflight.py", "scripts/install_hooks.py", "scripts/session_start.py",
                "scripts/claude_hooks", ".claude", "tests"]

_RE_SECTION = re.compile(r"^## (Standing (?:rule|principle)[^\n]*)$", re.M)
_RE_ENFORCER = re.compile(r"(?:scripts/[\w./-]+\.py|tests/[\w./-]+\.py|\.claude/[\w./-]+|`[\w./-]+\.py`|/lab-\w+)")
_RE_DATE = re.compile(r"(\d{4}-\d{2}-\d{2})")
_RE_POLICY_NUMBER = re.compile(r"(порог|депозит|threshold|deposit)[^\n]{0,40}?\b\d{2,}\b", re.I)


def _tracked_files() -> list:
    try:
        out = subprocess.run(["git", "ls-files"], cwd=ROOT, capture_output=True, text=True,
                             encoding="utf-8", errors="replace", timeout=30).stdout
        return out.split("\n")
    except Exception:  # noqa: BLE001
        return []


def _callers(enforcer: str, tracked: list) -> list:
    """Files under CALLER_FILES that mention the enforcer's basename."""
    base = os.path.basename(enforcer.strip("`"))
    if not base or base.startswith("/lab-"):
        return ["skill"] if enforcer.startswith("/lab-") else []
    hits = []
    for rel in tracked:
        if not any(rel == c or rel.startswith(c.rstrip("/") + "/") for c in CALLER_FILES):
            continue
        if os.path.basename(rel) == base:
            continue                      # the enforcer itself is not its caller
        try:
            txt = io.open(os.path.join(ROOT, rel), encoding="utf-8", errors="replace").read()
        except OSError:
            continue
        if base in txt:
            hits.append(rel)
    return hits


def sections(text: str) -> list:
    out = []
    heads = list(_RE_SECTION.finditer(text))
    for i, h in enumerate(heads):
        start = h.end()
        end = heads[i + 1].start() if i + 1 < len(heads) else len(text)
        body = text[start:end]
        # stop at the next non-standing "## " header inside the span
        nxt = re.search(r"^## ", body, re.M)
        if nxt:
            body = body[:nxt.start()]
        out.append((h.group(1).strip(), body))
    return out


def audit() -> list:
    text = io.open(CLAUDE_MD, encoding="utf-8").read()
    tracked = _tracked_files()
    today = datetime.now()
    rows = []
    for title, body in sections(text):
        dates = sorted(set(_RE_DATE.findall(body)))
        newest = dates[-1] if dates else None
        age = (today - datetime.strptime(newest, "%Y-%m-%d")).days if newest else None
        named = sorted(set(m.group(0) for m in _RE_ENFORCER.finditer(body)))
        enforcers = []
        for e in named:
            rel = e.strip("`")
            exists = e.startswith("/lab-") or os.path.exists(os.path.join(ROOT, rel)) \
                or any(t.endswith(rel) for t in tracked)
            enforcers.append((e, exists, _callers(e, tracked) if exists else []))
        live = [e for e, ok, callers in enforcers if ok and callers]
        valve = "review:ok" in body
        policy_number = bool(_RE_POLICY_NUMBER.search(body))
        red = (not live) and (age is None or age > GRACE_DAYS) and not valve
        rows.append({"title": title, "date": newest, "age": age, "enforcers": enforcers,
                     "live": live, "red": red, "valve": valve, "policy_number": policy_number})
    return rows


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--strict", action="store_true", help="код 1, если есть красные правила")
    ap.add_argument("--out", default=os.path.join("docs", "reports", "claude_md_audit.txt"))
    a = ap.parse_args()
    rows = audit()
    L = ["АУДИТ CLAUDE.md: правило -> исполнитель -> кто зовёт (льгота %d дн., клапан review:ok)" % GRACE_DAYS, ""]
    reds = 0
    for r in rows:
        mark = "КРАСНОЕ" if r["red"] else ("клапан" if r["valve"] and not r["live"] else "ok")
        reds += 1 if r["red"] else 0
        L.append("%-8s %-10s %4s дн  %s" % (mark, r["date"] or "без даты", r["age"] if r["age"] is not None else "-", r["title"][:90]))
        if not r["enforcers"]:
            L.append("             исполнитель не назван - правило живёт прозой")
        for e, ok, callers in r["enforcers"]:
            L.append("             %-40s %s  %s" % (e, "есть" if ok else "НЕТ ФАЙЛА",
                                                  ("зовут: " + ", ".join(callers[:3])) if callers else ("никто не зовёт" if ok else "")))
        if r["policy_number"]:
            L.append("             в тексте число-порог рядом с «порог/депозит» - место ему в таблице политики")
    L.append("")
    L.append("Правил: %d, красных: %d." % (len(rows), reds))
    L.append("ЧИТАТЬ ТАК: красное - правило без живого исполнителя старше льготы: превратить в")
    L.append("проверку с вызывающим или перенести в INFRA_LESSONS. «Никто не зовёт» - исполнитель")
    L.append("есть, но не подключён: тот же сбой, что отсутствие (CLAUDE.md, 14.08).")
    txt = "\n".join(L) + "\n"
    out = a.out if os.path.isabs(a.out) else os.path.join(ROOT, a.out)
    os.makedirs(os.path.dirname(out), exist_ok=True)
    io.open(out, "w", encoding="utf-8", newline="\n").write(txt)
    print(txt)
    return 1 if (a.strict and reds) else 0


if __name__ == "__main__":
    sys.exit(main())
