#!/usr/bin/env python3
"""T-599: the coverage MAP of the bot's setting surface - which settings were ever varied, how, and which never were.

WHY (17.10.2026, the operator): an agent asked for 'white spots in the research of the bot's settings' found a wrong swap accounting and similar, and never said that the
multiplier can be moved at DIFFERENT KNEES - which turned out (T-434, the lot-ladder shape arms) to be exactly an unexplored area.  Brainstorming from ideas misses what
lives INSIDE a known setting (the shape of a schedule over the knees).  This map starts from the other end: every field of SupervisorConfig, collapsed to its family
(buy/sell pairs, the numbered time windows), and for each family the machine-countable traces of research: findings, tasks, journals, reports, and - the part that says
'varied' - the lab scripts that name the family inside a quoted string or a keyword (an arm's patch, a search space, a sampled geometry).

    python -X utf8 scripts/config_surface_map.py                  print the map
    python -X utf8 scripts/config_surface_map.py --write          also write docs/reports/T599_config_surface.json and .txt
    python -X utf8 scripts/config_surface_map.py --self-test

TIERS (a count, not a verdict; the lenses of the white-spot search read the tiers and judge):
  T0 NONE        no lab script names the family and no document does: never touched
  T1 WORDS ONLY  documents name it, no lab script does: discussed, never varied by a script
  T2 ONE SCRIPT  exactly one lab script varies it: a single study (or a single driver)
  T3 SEVERAL     two or more lab scripts, but no FINDINGS line carries it
  T4 STUDIED     two or more lab scripts and a FINDINGS line
A 'generic' script (it names more than GENERIC_FAMILIES families: a validator, a set-file reader, a config dumper) is not evidence that anything was varied and is left out.
"""
import argparse
import dataclasses
import io
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GENERIC_FAMILIES = 45                 # a script naming more families than this is a reader / validator / dumper of the whole config
WINDOW_RE = re.compile(r"^(intraday_(?:first_order|stop_trade))_window\d+_(start|end)_(hour|minute)$")
SHAPE_WORDS = ("start", "stop", "level", "corr", "add", "mult", "factor", "decay", "after", "at_", "step", "max_", "min_", "limit", "keep", "partial", "gap")
GROUPS = (("lot", ("lots", "lot_", "mult", "currency_for_min_lot")), ("grid", ("grid_",)), ("take", ("take_pro", "tp_", "take_profit")),
          ("close", ("close_", "partial_exit", "reopen_", "pause_on_close", "noloss")), ("riskoff", ("riskoff",)), ("gap", ("gap_",)),
          ("time", ("intraday", "trade_", "new_position", "min_time_step", "pauses")), ("guard", ("guard_",)), ("filter", ("adx", "atr", "vol_", "candle", "revers", "spread")),
          ("probe", ("probe",)), ("exec", ("round_", "mt5_", "touch_", "conv_", "min_leverage", "timeframe", "bars", "poll_", "ttl_", "command_file", "symbol", "max_open")))


def family(name):
    m = WINDOW_RE.match(name)
    if m:
        return "%s_window*_%s_%s" % (m.group(1), m.group(2), m.group(3))
    for suf in ("_buy", "_sell"):
        if name.endswith(suf):
            return name[:-len(suf)]
    return name


def group_of(fam):
    for g, keys in GROUPS:
        if any(k in fam for k in keys):
            return g
    return "other"


def field_comments(src):
    """{field name: comment} from the source lines of the config: the '#' block right above a field of the SupervisorConfig class, then ' | ', then the inline comment.  The first line of a name wins."""
    start = next(i for i, ln in enumerate(src) if ln.startswith("class SupervisorConfig"))
    pos = {}
    for i in range(start, len(src)):
        m = re.match(r"^    ([a-zA-Z_][a-zA-Z0-9_]*)\s*:\s*", src[i])
        if m and m.group(1) not in pos:
            pos[m.group(1)] = i
    out = {}
    for name, i in pos.items():
        j, block = i - 1, []
        while j > start and src[j].strip().startswith("#"):
            block.append(src[j].strip().lstrip("# ").strip())
            j -= 1
        inl = src[i].split("#", 1)[1].strip() if "#" in src[i] else ""
        out[name] = (" ".join(reversed(block)) + " | " + inl).strip(" |")
    return out


def config_fields(root=ROOT):
    sys.path.insert(0, root)
    import python_bridge.config as C
    comments = field_comments(io.open(C.__file__, encoding="utf-8").read().splitlines())      # the file that was imported, wherever the copy of this script sits
    out = []
    for f in dataclasses.fields(C.SupervisorConfig):
        d = f.default if f.default is not dataclasses.MISSING else (f.default_factory() if f.default_factory is not dataclasses.MISSING else None)
        out.append({"name": f.name, "type": str(f.type).replace("typing.", ""), "default": repr(d)[:60], "comment": comments.get(f.name, "")[:260]})
    return out


def families_of(fields):
    fams = {}
    for f in fields:
        fam = family(f["name"])
        e = fams.setdefault(fam, {"family": fam, "fields": [], "type": f["type"], "default": f["default"], "comment": f["comment"], "group": group_of(fam)})
        e["fields"].append(f["name"])
        if not e["comment"] and f["comment"]:
            e["comment"] = f["comment"]
    return fams


def _text(path):
    try:
        with io.open(path, encoding="utf-8", errors="replace") as fh:
            return fh.read()
    except OSError:
        return ""


def _walk(root, sub, exts):
    base = os.path.join(root, sub)
    out = []
    for b, _d, files in os.walk(base):
        for f in files:
            if f.endswith(exts):
                out.append(os.path.join(b, f))
    return sorted(out)


SELF_TASK = "T-599"                 # the search for white spots is not evidence of research on a setting: its task, its reports and every line that names it are left out of the corpora
SELF_REPORT_PREFIX = "T599_"        # (found 17.10: once the map's own report listed every family, no family could stay T0 - the map counted itself)


def _without_self(text):
    return "\n".join(ln for ln in text.splitlines() if SELF_TASK not in ln)


def corpora(root=ROOT):
    """{'scripts': {name: text}, 'findings': text, 'tasks': {id: text}, 'journals': text, 'reports': text, 'manuals': text}"""
    scripts = {}
    for p in _walk(root, "scripts", (".py",)):
        n = os.path.basename(p)
        if n in ("config_surface_map.py",):
            continue
        scripts[n] = _text(p)
    findings = _without_self("\n".join(_text(p) for p in [os.path.join(root, "docs", "FINDINGS.md"), os.path.join(root, "docs", "FINDINGS_LEDGER.md")] + _walk(root, os.path.join("docs", "findings_archive"), (".md",))))
    tasks = {}
    for m in re.finditer(r"\n  - id: ((?:T|D)-\d+)\n(.*?)(?=\n  - id: |\Z)", _text(os.path.join(root, "docs", "tasks.yaml")).replace("\r\n", "\n"), re.S):
        if m.group(1) != SELF_TASK:
            tasks[m.group(1)] = m.group(2)
    journals = _without_self("\n".join(_text(p) for p in _walk(root, os.path.join("docs", "journal"), (".md",))))
    reports = "\n".join(_text(p) for p in _walk(root, os.path.join("docs", "reports"), (".txt", ".md", ".yaml")) if not os.path.basename(p).startswith(SELF_REPORT_PREFIX))
    manuals = "\n".join(_text(os.path.join(root, "docs", n)) for n in ("PIPELINE_MAP.md", "ARCHITECTURE.md", "CONFIG_REFERENCE.md") if os.path.exists(os.path.join(root, "docs", n)))
    return {"scripts": scripts, "findings": findings, "tasks": tasks, "journals": journals, "reports": reports, "manuals": manuals}


def pattern(fam):
    if "window*" in fam:
        return re.compile(r"(?<![A-Za-z0-9_])" + re.escape(fam.split("window*")[0]) + r"window")
    return re.compile(r"(?<![A-Za-z0-9_])" + re.escape(fam) + r"(?:_buy|_sell)?(?![A-Za-z0-9_])")


SIDE_TAIL = r"""(?:_buy|_sell|_%s|_\{[^}'"\s]*\}|_\*|_)?"""     # the side as a suffix, a %s / {side} placeholder, a glob star, or a bare underscore before a concatenation


def quoted_pattern(fam):
    """The family inside quotes (a patch key, a search-space name, a sampled field, a key built with a side placeholder: "x_base_%s" % side, f"x_base_{side}", "x_base_" + side, "x_base_*")
    or as a keyword argument: how a lab script VARIES a setting.  Found 17.10 on t351_partial_sweep.py, which builds its keys with %s and had read as 'never varied'."""
    if "window*" in fam:
        base = re.escape(fam.split("window*")[0]) + "window"
        return re.compile(r"""["']%s""" % base)
    n = re.escape(fam)
    return re.compile(r"""["']%s%s["']|(?<![A-Za-z0-9_])%s(?:_buy|_sell)?\s*=(?!=)""" % (n, SIDE_TAIL, n))


def coverage(fams, corp):
    pats = dict((f, pattern(f)) for f in fams)
    qpats = dict((f, quoted_pattern(f)) for f in fams)
    # which scripts are generic readers of the whole config
    hits_by_script = {}
    for sname, txt in corp["scripts"].items():
        hits_by_script[sname] = set(f for f, q in qpats.items() if q.search(txt))
    generic = set(s for s, h in hits_by_script.items() if len(h) > GENERIC_FAMILIES)
    rows = []
    for fam, e in sorted(fams.items()):
        p = pats[fam]
        scripts = sorted(s for s, h in hits_by_script.items() if fam in h and s not in generic)
        n_find = sum(1 for ln in corp["findings"].splitlines() if p.search(ln))
        tasks = sorted(t for t, tx in corp["tasks"].items() if p.search(tx))
        n_journal = sum(1 for ln in corp["journals"].splitlines() if p.search(ln))
        n_reports = sum(1 for ln in corp["reports"].splitlines() if p.search(ln))
        n_manual = sum(1 for ln in corp["manuals"].splitlines() if p.search(ln))
        words = n_find + len(tasks) + n_journal + n_reports + n_manual
        if not scripts and not words:
            tier = "T0 NONE"
        elif not scripts:
            tier = "T1 WORDS ONLY"
        elif len(scripts) == 1:
            tier = "T2 ONE SCRIPT"
        elif n_find == 0:
            tier = "T3 SEVERAL"
        else:
            tier = "T4 STUDIED"
        shape = [w for w in SHAPE_WORDS if w in fam]
        rows.append({"family": fam, "group": e["group"], "n_fields": len(e["fields"]), "type": e["type"], "default": e["default"], "tier": tier, "scripts": scripts,
                     "n_scripts": len(scripts), "n_findings": n_find, "n_tasks": len(tasks), "tasks": tasks[:8], "n_journal": n_journal, "n_reports": n_reports,
                     "n_manuals": n_manual, "shape_words": shape, "comment": e["comment"]})
    return rows, sorted(generic)


def render(rows, generic):
    tiers = {}
    for r in rows:
        tiers.setdefault(r["tier"], []).append(r)
    out = ["T-599: COVERAGE MAP OF THE BOT'S SETTING SURFACE (scripts/config_surface_map.py, %d families from %d fields; generic scripts left out: %s)" % (
        len(rows), sum(r["n_fields"] for r in rows), ", ".join(generic) or "none")]
    out.append("tier counts: " + "; ".join("%s %d" % (t, len(v)) for t, v in sorted(tiers.items())))
    for t in sorted(tiers):
        out.append("")
        out.append("== %s (%d families)" % (t, len(tiers[t])))
        for r in sorted(tiers[t], key=lambda x: (x["group"], x["family"])):
            out.append("  %-7s %-52s scripts=%-2d findings=%-3d tasks=%-3d journal=%-3d default=%-10s %s" % (
                r["group"], r["family"], r["n_scripts"], r["n_findings"], r["n_tasks"], r["n_journal"], r["default"][:10],
                ("[" + ",".join(r["scripts"][:3]) + "]") if r["scripts"] else ""))
    return "\n".join(out) + "\n"


def write_reports(rows, generic, text, root=ROOT):
    d = os.path.join(root, "docs", "reports")
    os.makedirs(d, exist_ok=True)
    with io.open(os.path.join(d, "T599_config_surface.json"), "w", encoding="utf-8", newline="\n") as fh:
        json.dump({"generic": generic, "families": rows}, fh, ensure_ascii=False, indent=1)
    with io.open(os.path.join(d, "T599_config_surface.txt"), "w", encoding="utf-8", newline="\n") as fh:
        fh.write(text)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n", 2)[0])
    ap.add_argument("--write", action="store_true")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()
    fields = config_fields()
    fams = families_of(fields)
    rows, generic = coverage(fams, corpora())
    text = render(rows, generic)
    print(text)
    if a.write:
        write_reports(rows, generic, text)
        print("written docs/reports/T599_config_surface.json and .txt")
    return 0


def self_test():
    import tempfile
    bad = []

    def check(cond, msg):
        if not cond:
            bad.append(msg)

    # templates, not literal field names: scripts/fields_glossary.py counts a script that NAMES a field as its reader and demands a description for it
    win = "intraday_first_order_window%d_start_hour"
    win_end = "intraday_stop_trade_window%d_end_minute"
    check(family("grid_step_base_pips_buy") == "grid_step_base_pips" and family("grid_step_base_pips_sell") == "grid_step_base_pips", "buy and sell collapse to one family")
    check(family(win % 7) == "intraday_first_order_window*_start_hour", "numbered windows collapse")
    check(family(win_end % 10) == "intraday_stop_trade_window*_end_minute", "window 10 collapses too")
    check(family("trade_buy") == "trade" and family("symbol") == "symbol", "a plain field is its own family; the side suffix is cut")
    check(group_of("mult_start_base") == "lot" and group_of("grid_level2_start_base") == "grid" and group_of("zzz") == "other", "groups by name")
    check(pattern("mult_start_base").search("x mult_start_base_buy y") and not pattern("mult_start_base").search("xmult_start_base2"), "the pattern respects identifier borders")
    check(quoted_pattern("mult_start_base").search('{"mult_start_base_buy": 5}') and quoted_pattern("mult_start_base").search("cfg(mult_start_base=3)")
          and not quoted_pattern("mult_start_base").search("# the mult_start_base field is discussed"), "quoted or keyword = varied; a comment is not")
    check(not quoted_pattern("lots_base").search("if lots_base == 5") and not quoted_pattern("lots_base").search("x == lots_base") and quoted_pattern("lots_base").search("lots_base_sell = 5"),
          "a comparison is not a keyword")
    qp = quoted_pattern("pe_at_base")
    check(qp.search('cfg["pe_at_base_%s" % side] = 3') and qp.search('cfg[f"pe_at_base_{side}"] = 3') and qp.search('k = "pe_at_base_" + side') and qp.search('FIELDS = ["pe_at_base_*"]'),
          "a key built with a side placeholder (%s, {side}, a concatenation, a star) is a variation")
    check(not qp.search('"pe_at_base_other"') and not qp.search('"pe_at_base_x_%s"') and not qp.search("# pe_at_base_%s is discussed") and not qp.search('"my_pe_at_base_%s"'),
          "a longer name is another family, a comment is not a variation")
    toy_src = ["class Other:", "    zz: int = 1", "class SupervisorConfig:", "    # block line one", "    # block line two", "    alpha: int = 1  # inline note", "    beta: int = 2",
               "    # about gamma", "    gamma: int = 3", "    alpha: int = 9  # a later duplicate"]
    fc = field_comments(toy_src)
    check(fc == {"alpha": "block line one block line two | inline note", "beta": "", "gamma": "about gamma"}, "field comments: the block above in reading order, the inline note, the first line of a name wins: %s" % fc)
    toy_fields = [{"name": "a_buy", "type": "int", "default": "1", "comment": ""}, {"name": "a_sell", "type": "int", "default": "1", "comment": "sell note"},
                  {"name": "b_buy", "type": "int", "default": "2", "comment": "first"}, {"name": "b_sell", "type": "int", "default": "2", "comment": "second"}]
    tf = families_of(toy_fields)
    check(sorted(tf) == ["a", "b"] and tf["a"]["comment"] == "sell note" and tf["b"]["comment"] == "first" and tf["a"]["fields"] == ["a_buy", "a_sell"], "a family takes the first non-empty comment of its fields: %s" % tf)
    fams = dict((f, {"family": f, "fields": [f], "type": "int", "default": "1", "comment": "", "group": group_of(f)})
                for f in ("alpha_base", "beta_base", "gamma_base", "delta_base", "epsilon_base", "eta_base", "mult_start_base", "theta_base", "iota_base", "kappa_base"))
    corp = {"scripts": {"s1.py": 'ARMS = {"x": {"beta_base_buy": 1, "gamma_base": 2}}', "s2.py": 'SPACE = ["gamma_base", "delta_base"]', "s3.py": "alpha_base = 1",
                        "s4.py": 'P = {"eta_base": 1}', "s5.py": 'Q = dict(eta_base_sell=2)'},
            "findings": "gamma_base was studied here\nother line\ngamma_base_sell again", "tasks": {"T-1": "uses delta_base in words only: epsilon_base"},
            "journals": "iota_base was run once", "reports": "kappa_base table", "manuals": "theta_base: the default is 3"}
    rows, generic = coverage(fams, corp)
    t = dict((r["family"], r["tier"]) for r in rows)
    r_by = dict((r["family"], r) for r in rows)
    check(t["gamma_base"] == "T4 STUDIED", "two scripts and a FINDINGS line: studied: %s" % t)
    check(t["beta_base"] == "T2 ONE SCRIPT", "one script: one script: %s" % t)
    check(t["delta_base"] == "T2 ONE SCRIPT", "one script plus a task is still one script: %s" % t)
    check(t["eta_base"] == "T3 SEVERAL", "two scripts, no FINDINGS line: several: %s" % t)
    check(t["epsilon_base"] == "T1 WORDS ONLY", "named only in a task: words only: %s" % t)
    check(t["alpha_base"] == "T2 ONE SCRIPT", "a keyword assignment in one script is one script")
    check(t["mult_start_base"] == "T0 NONE", "a family named nowhere is T0 even when it is a shape word family: %s" % t)
    check(t["theta_base"] == "T1 WORDS ONLY" and r_by["theta_base"]["n_manuals"] == 1, "named only in a manual: words only: %s" % t)
    check(t["iota_base"] == "T1 WORDS ONLY" and r_by["iota_base"]["n_journal"] == 1, "named only in a journal: words only: %s" % t)
    check(t["kappa_base"] == "T1 WORDS ONLY" and r_by["kappa_base"]["n_reports"] == 1, "named only in a report: words only: %s" % t)
    check(r_by["gamma_base"]["scripts"] == ["s1.py", "s2.py"] and r_by["gamma_base"]["n_scripts"] == 2 and r_by["gamma_base"]["n_findings"] == 2,
          "the row carries the script names (sorted) and the counts (findings by LINE): %s" % r_by["gamma_base"])
    check(r_by["delta_base"]["tasks"] == ["T-1"] and r_by["delta_base"]["n_tasks"] == 1 and r_by["epsilon_base"]["n_tasks"] == 1, "tasks are listed by id")
    check(r_by["mult_start_base"]["shape_words"] == ["start", "mult"] and r_by["alpha_base"]["shape_words"] == [], "shape words come from the family name: %s" % r_by["mult_start_base"]["shape_words"])
    check(r_by["alpha_base"]["n_fields"] == 1 and r_by["alpha_base"]["group"] == "other", "the row carries fields count and group")
    fams2 = dict(fams)
    fams2["zeta_base"] = {"family": "zeta_base", "fields": ["zeta_base"], "type": "int", "default": "1", "comment": "", "group": "other"}
    rows2, _g = coverage(fams2, corp)
    check(dict((r["family"], r["tier"]) for r in rows2)["zeta_base"] == "T0 NONE", "named nowhere: none")
    def many_of(n):
        return dict((("f%d_base" % i), {"family": "f%d_base" % i, "fields": ["f%d_base" % i], "type": "int", "default": "1", "comment": "", "group": "other"}) for i in range(n))

    def dump_of(n):
        return {"scripts": {"dump.py": " ".join('"f%d_base"' % i for i in range(n))}, "findings": "", "tasks": {}, "journals": "", "reports": "", "manuals": ""}
    rows3, gen3 = coverage(many_of(GENERIC_FAMILIES + 3), dump_of(GENERIC_FAMILIES + 3))
    check(gen3 == ["dump.py"] and all(r["tier"] == "T0 NONE" for r in rows3), "a script that names the whole config is generic and proves nothing")
    rows4, gen4 = coverage(many_of(GENERIC_FAMILIES), dump_of(GENERIC_FAMILIES))
    check(gen4 == [] and all(r["tier"] == "T2 ONE SCRIPT" for r in rows4), "a script naming exactly the limit is still a study, not a dumper")
    rows5, gen5 = coverage(many_of(GENERIC_FAMILIES + 1), dump_of(GENERIC_FAMILIES + 1))
    check(gen5 == ["dump.py"], "one family over the limit makes it generic")
    wf = {"intraday_first_order_window*_start_hour": {"family": "intraday_first_order_window*_start_hour", "fields": [win % 1, win % 2],
                                                      "type": "int", "default": "0", "comment": "", "group": "time"}}
    rows6, _g6 = coverage(wf, {"scripts": {"w.py": 'P = {"%s": 7}' % (win % 3)}, "findings": "%s moved\nunrelated" % (win % 3), "tasks": {},
                               "journals": "", "reports": "", "manuals": ""})
    check(rows6[0]["tier"] == "T2 ONE SCRIPT" and rows6[0]["n_fields"] == 2 and rows6[0]["n_findings"] == 1, "a numbered window is matched by the collapsed family, in scripts and in words: %s" % rows6)
    with tempfile.TemporaryDirectory() as td:
        for sub in ("docs/findings_archive", "docs/journal", "docs/reports", "scripts"):
            os.makedirs(os.path.join(td, *sub.split("/")))
        with open(os.path.join(td, "docs", "tasks.yaml"), "w", encoding="utf-8") as fh:
            fh.write("\n  - id: T-1\n    status: open\n    x: mult_start_base\n\n  - id: T-2\n    y: other\n\n  - id: %s\n    z: zeta-task\n" % SELF_TASK)
        for rel, body in (("docs/FINDINGS.md", "f-main\n%s zeta-find\nf-after" % SELF_TASK), ("docs/FINDINGS_LEDGER.md", "f-ledger"), ("docs/findings_archive/a.md", "f-archive"),
                          ("docs/journal/j.md", "j-body\n%s zeta-journal\nj-other\nj-t5 T-5 kept" % SELF_TASK), ("docs/reports/r.txt", "r-body"), ("docs/reports/skip.json", "r-json"),
                          ("docs/reports/%sself.txt" % SELF_REPORT_PREFIX, "zeta-report"), ("scripts/foo.py", "foo = 1"), ("scripts/config_surface_map.py", "SELF = 1")):
            with open(os.path.join(td, *rel.split("/")), "w", encoding="utf-8") as fh:
                fh.write(body)
        c = corpora(td)
        check(sorted(c["tasks"]) == ["T-1", "T-2"] and "mult_start_base" in c["tasks"]["T-1"], "tasks are split by id; the search's own task is left out: %s" % sorted(c["tasks"]))
        check(all(w in c["findings"] for w in ("f-main", "f-ledger", "f-archive", "f-after")), "findings = FINDINGS + ledger + archive: %r" % c["findings"])
        check("j-body" in c["journals"] and "j-other" in c["journals"] and "j-t5" in c["journals"] and "r-body" in c["reports"] and "r-json" not in c["reports"],
              "journals and text reports are read (another task's line stays), json reports are not")
        check("zeta" not in c["findings"] and "zeta" not in c["journals"] and "zeta" not in c["reports"] and "zeta" not in "".join(c["tasks"].values()),
              "the search's own task, reports and lines are not evidence of research: findings %r journals %r reports %r" % (c["findings"], c["journals"], c["reports"]))
        check(sorted(c["scripts"]) == ["foo.py"], "the scripts are the lab scripts without the map itself: %s" % sorted(c["scripts"]))
    real = config_fields()
    names = [f["name"] for f in real]
    check(len(real) > 200 and len(set(names)) == len(names) and "mult_start_base_buy" in names and "mult_start_base_sell" in names, "the real config is read: %d fields" % len(real))
    rf = families_of(real)
    check(sorted(rf["mult_start_base"]["fields"]) == ["mult_start_base_buy", "mult_start_base_sell"] and len(rf) < len(real), "buy/sell pairs share one family in the real config")
    check(any(f["comment"] for f in real), "field comments are read from the source")
    by_name = dict((f["name"], f) for f in real)
    check(by_name["mult_start_base_buy"]["default"] == "3" and by_name["lots_base_buy"]["default"] == "0.01", "defaults are the dataclass defaults: %s" % by_name["mult_start_base_buy"]["default"])
    factory_fields = [f for f in real if f["name"] in ("trade_pauses", "new_position_pauses", "riskoff_windows")]
    check(len(factory_fields) == 3 and all(f["default"] != "None" for f in factory_fields), "a default_factory field shows its produced default: %s" % [f["default"] for f in factory_fields])
    text = render(rows, generic)
    with tempfile.TemporaryDirectory() as td2:
        write_reports(rows, generic, text, td2)
        with io.open(os.path.join(td2, "docs", "reports", "T599_config_surface.json"), encoding="utf-8") as fh:
            back = json.load(fh)
        with io.open(os.path.join(td2, "docs", "reports", "T599_config_surface.txt"), encoding="utf-8", newline="") as fh:
            back_txt = fh.read()
        check(back == json.loads(json.dumps({"generic": generic, "families": rows})) and back_txt == text and "\r" not in back_txt, "the written report round-trips with LF endings")
    check("T4 STUDIED" in text and "gamma_base" in text, "the rendering names tiers and families")
    check("tier counts: T0 NONE 1; T1 WORDS ONLY 4; T2 ONE SCRIPT 3; T3 SEVERAL 1; T4 STUDIED 1" in text, "the tier counts line: %s" % text.splitlines()[1])
    check(text.index("== T0 NONE") < text.index("== T4 STUDIED") and "scripts=2" in text and "findings=2" in text, "tiers come in order and rows carry counts")
    check(group_of("take_proffit_level1_base") == "take" and group_of("close_basket_at_level") == "close" and group_of("lots_base") == "lot" and group_of("riskoff_x") == "riskoff"
          and group_of("gap_x") == "gap", "groups by name, more")
    if bad:
        print("config_surface_map self-test: FAILED")
        for m in bad:
            print("  -", m)
        return 1
    print("config_surface_map self-test: OK")
    return 0


if __name__ == "__main__":
    sys.exit(main())
