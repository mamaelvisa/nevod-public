# -*- coding: utf-8 -*-
"""T-550 phase 3 (a): the import closure of the live layer.

What must the install package for the thin VPS carry? Not a hand-made list (a hand-made list
rots the day somebody adds an import): the files the live entry points reach by `import`, found
by READING the source (ast), never by importing it. Importing the live modules would touch
MetaTrader5, and the closure has to be computable on a machine with no terminal.

    python -X utf8 scripts/vps_import_closure.py                    # report for the default entry points
    python -X utf8 scripts/vps_import_closure.py --json out.json    # the same, machine-readable
    python -X utf8 scripts/vps_import_closure.py --requirements     # pinned third-party lines
    python -X utf8 scripts/vps_import_closure.py --import-cost      # resident memory each third-party import adds
    python -X utf8 scripts/vps_import_closure.py --self-test

What it finds, and what it says it cannot:
  * `import a.b`, `from a.b import c` (c also tried as a submodule), relative imports, and every
    parent `__init__.py` (Python runs them on import); imports inside functions and try/except
    count (a lazy import is still needed at run time); `if TYPE_CHECKING:` bodies do not;
  * `importlib.import_module("x")` and `__import__("x")` with a CONSTANT argument; a computed
    argument is listed under `dynamic` - the closure does not know it, a human must;
  * scripts are run as `python scripts/x.py`, so a script's own folder leads sys.path: files
    under scripts/ and gui/ resolve flat imports (`import stan_alert`) against their own folder
    first, as the interpreter does;
  * files launched by NAME (a subprocess of scripts/stan_alert.py) are not imports: they are
    reported as string references, with `in_closure` saying whether the closure already has them;
  * absolute paths written into the closure's strings (C:/MT5Live...) are listed: each one is a
    place where the VPS must either have the same path or the code must change.
Third-party pins describe THIS interpreter's environment (importlib.metadata): they are the
versions the live layer is known to run with here, not a statement about the VPS.
Exit code 1 when a file does not parse or an import is unresolved, so a caller can refuse."""

from __future__ import annotations

import argparse
import ast
import json
import os
import re
import subprocess
import sys
import tempfile
from collections import deque
from importlib import machinery, metadata

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

#: the live layer: the bot, its watchdog, the pause tool, the alert helper, the control window
DEFAULT_ENTRIES = (
    "scripts/live_bot_demo.py",
    "scripts/live_watchdog.py",
    "scripts/live_pause.py",
    "scripts/stan_alert.py",
    "gui/live_server.py",
)

#: folders whose files run as scripts: the file's own folder leads sys.path
SCRIPT_DIRS = ("scripts", "gui")

STDLIB = frozenset(getattr(sys, "stdlib_module_names", ())) | frozenset(sys.builtin_module_names)

_STRING_REF_EXT = (".py", ".ps1", ".cmd", ".bat")
_ABS_PATH = re.compile(r"^[A-Za-z]:[\\/]|^/(?:mnt|home|data|opt)/")


def _is_type_checking(test: ast.AST) -> bool:
    return ((isinstance(test, ast.Name) and test.id == "TYPE_CHECKING")
            or (isinstance(test, ast.Attribute) and test.attr == "TYPE_CHECKING"))


def _iter_nodes(node: ast.AST, lazy: bool = False):
    """Every node under `node` with a flag `lazy` (inside a function or lambda). Bare string
    statements (docstrings) are not descended into; the body of `if TYPE_CHECKING:` is skipped."""
    for child in ast.iter_child_nodes(node):
        if isinstance(child, ast.Expr) and isinstance(child.value, ast.Constant) \
                and isinstance(child.value.value, str):
            continue
        if isinstance(child, ast.If) and _is_type_checking(child.test):
            for sub in child.orelse:
                yield sub, lazy
                yield from _iter_nodes(sub, lazy)
            continue
        yield child, lazy
        inner = lazy or isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda))
        yield from _iter_nodes(child, inner)


def basename_index(root: str) -> dict:
    """lower-case file name -> posix paths of every script-like file under scripts/, gui/, tools/ and
    deploy/ (a name that exists once is an unambiguous reference when a string says only the name)."""
    out: dict = {}
    for top in SCRIPT_DIRS + ("tools", "deploy"):
        for dirpath, dirnames, filenames in os.walk(os.path.join(root, top)):
            dirnames[:] = [d for d in dirnames if d != "__pycache__"]
            for fn in filenames:
                if fn.lower().endswith(_STRING_REF_EXT):
                    rel = os.path.relpath(os.path.join(dirpath, fn), root).replace(os.sep, "/")
                    out.setdefault(fn.lower(), []).append(rel)
    return out


def _path_widening(tree: ast.AST) -> list:
    """Script folders a file puts on sys.path ITSELF: it calls sys.path.insert/append/extend and
    names the folder as a string (`os.path.join(ROOT, "scripts")`, possibly through a loop
    variable, which a static read cannot follow). A heuristic, and an over-approximation on purpose:
    a package that carries one folder too many is a lesser failure than one that lacks a module."""
    mutates, named = False, set()
    for node in ast.walk(tree):
        if (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                and node.func.attr in ("insert", "append", "extend")
                and isinstance(node.func.value, ast.Attribute) and node.func.value.attr == "path"
                and isinstance(node.func.value.value, ast.Name) and node.func.value.value.id == "sys"):
            mutates = True
        elif isinstance(node, ast.Constant) and node.value in SCRIPT_DIRS:
            named.add(node.value)
    return sorted(named) if mutates else []


class Closure:
    """The crawl. `files` maps a posix path (relative to root) to the first importer that needed it."""

    def __init__(self, root: str, entries, prune=None):
        self.root = os.path.abspath(root)
        self.entries = list(entries)
        self.prune = dict(prune or {})       # module -> reason: its imports are NOT followed (a DECISION, reported)
        self.pruned: dict = {}
        self.files: dict = {}
        self.lazy_imports = 0
        self.third_party: dict = {}
        self.stdlib: set = set()
        self.namespace: set = set()
        self.unresolved: list = []
        self.dynamic: list = []
        self.string_refs: list = []
        self.abs_paths: list = []
        self.path_widened: dict = {}
        self.errors: list = []
        self._basenames: dict = {}
        self._dists = None

    # ---- paths -----------------------------------------------------------------------------
    def _rel(self, path: str) -> str:
        return os.path.relpath(path, self.root).replace(os.sep, "/")

    def _index_basenames(self):
        self._basenames = basename_index(self.root)

    def _search_dirs(self, rel: str) -> list:
        top = rel.split("/")[0]
        if top in SCRIPT_DIRS:
            own = os.path.dirname(rel)
            return [own, ""] if own else [""]
        return [""]

    @staticmethod
    def _package_of(rel: str) -> str:
        parts = rel[:-3].split("/") if rel.endswith(".py") else rel.split("/")
        if parts and parts[-1] == "__init__":
            parts = parts[:-1]
        elif parts:
            parts = parts[:-1]
        return ".".join(parts)

    # ---- resolution ------------------------------------------------------------------------
    def _resolve(self, dotted: str, search: list, allow_ns: bool):
        """(files, namespace_dirs) executed by `import dotted`, or None when its first part is
        not found in any search dir. Regular modules and packages win over namespace folders."""
        parts = dotted.split(".")
        for base in search:
            found, ns, cur = [], [], base
            for i, part in enumerate(parts):
                d = os.path.join(self.root, cur, part) if cur else os.path.join(self.root, part)
                init, mod = os.path.join(d, "__init__.py"), d + ".py"
                if os.path.isfile(init):
                    found.append(self._rel(init))
                    cur = f"{cur}/{part}" if cur else part
                elif os.path.isfile(mod):
                    found.append(self._rel(mod))
                    break
                elif allow_ns and os.path.isdir(d):
                    ns.append(f"{cur}/{part}" if cur else part)
                    cur = f"{cur}/{part}" if cur else part
                else:
                    break
            if found or ns:
                return found, ns
        return None

    def _third_party(self, top: str):
        """(dist name or None, version or None) when `top` is an installed module outside root."""
        outside = [p for p in sys.path if p and not os.path.abspath(p).startswith(self.root)]
        try:
            spec = machinery.PathFinder.find_spec(top, outside)
        except (ImportError, ValueError, AttributeError, OSError):
            spec = None
        if spec is None:
            return None
        if self._dists is None:
            try:
                self._dists = metadata.packages_distributions()
            except Exception:  # noqa: BLE001 - a broken metadata folder must not stop the crawl
                self._dists = {}
        names = self._dists.get(top) or []
        if not names:
            # packages_distributions() misses distributions whose metadata has no top_level.txt
            # and no file list (flask and pip on this machine): the usual dist name is the module name
            for guess in (top, top.replace("_", "-")):
                try:
                    return (guess, metadata.version(guess))
                except metadata.PackageNotFoundError:
                    continue
            return (None, None)
        try:
            return (names[0], metadata.version(names[0]))
        except metadata.PackageNotFoundError:
            return (names[0], None)

    def _add(self, rel: str, importer, queue):
        if rel not in self.files:
            self.files[rel] = importer or "entry"
            queue.append(rel)

    def _import(self, dotted: str, importer: str, line: int, search: list, queue,
                quiet: bool = False) -> bool:
        for key in self.prune:
            if dotted == key or dotted.startswith(key + "."):
                self.pruned.setdefault(key, []).append(f"{importer}:{line}")
                return True
        top = dotted.split(".")[0]
        hit = self._resolve(dotted, search, allow_ns=False)
        if hit and hit[0]:
            for rel in hit[0]:
                self._add(rel, importer, queue)
            return True
        if quiet:
            return False
        if top in STDLIB:
            self.stdlib.add(top)
            return True
        tp = self._third_party(top)
        if tp is not None:
            entry = self.third_party.setdefault(top, {"dist": tp[0], "version": tp[1], "importers": []})
            if importer not in entry["importers"]:
                entry["importers"].append(importer)
            return True
        hit = self._resolve(dotted, search, allow_ns=True)
        if hit:
            for rel in hit[0]:
                self._add(rel, importer, queue)
            self.namespace.update(hit[1])
            return True
        self.unresolved.append({"module": dotted, "importer": importer, "line": line})
        return False

    # ---- one file --------------------------------------------------------------------------
    def _scan(self, rel: str, queue):
        try:
            with open(os.path.join(self.root, rel), "rb") as fh:
                tree = ast.parse(fh.read(), filename=rel)
        except (OSError, SyntaxError, ValueError) as exc:
            self.errors.append({"file": rel, "error": f"{type(exc).__name__}: {exc}"})
            return
        search, pkg = self._search_dirs(rel), self._package_of(rel)
        widen = [d for d in _path_widening(tree) if d not in search]
        if widen:
            self.path_widened[rel] = widen
            search = search + widen
        for node, lazy in _iter_nodes(tree):
            if isinstance(node, (ast.Import, ast.ImportFrom)):
                self.lazy_imports += 1 if lazy else 0
            if isinstance(node, ast.Import):
                for alias in node.names:
                    self._import(alias.name, rel, node.lineno, search, queue)
            elif isinstance(node, ast.ImportFrom):
                self._from_import(node, rel, search, pkg, queue)
            elif isinstance(node, ast.Call):
                self._call(node, rel, search, queue)
            elif isinstance(node, ast.Constant) and isinstance(node.value, str):
                self._string(node.value, rel, node.lineno)

    def _from_import(self, node: ast.ImportFrom, rel: str, search: list, pkg: str, queue):
        if node.level:
            parts = pkg.split(".") if pkg else []
            keep = len(parts) - (node.level - 1)
            if keep < 0 or not parts:
                self.unresolved.append({"module": "." * node.level + (node.module or ""),
                                        "importer": rel, "line": node.lineno})
                return
            base = ".".join(parts[:keep] + ([node.module] if node.module else []))
            search = [""]
        else:
            base = node.module or ""
        if base:
            self._import(base, rel, node.lineno, search, queue)
        for alias in node.names:
            if alias.name != "*" and base:
                self._import(f"{base}.{alias.name}", rel, node.lineno, search, queue, quiet=True)
            elif alias.name != "*" and not base:
                self._import(alias.name, rel, node.lineno, search, queue, quiet=True)

    def _call(self, node: ast.Call, rel: str, search: list, queue):
        fn = node.func
        name = fn.attr if isinstance(fn, ast.Attribute) else getattr(fn, "id", None)
        if name not in ("import_module", "__import__") or not node.args:
            return
        arg = node.args[0]
        if isinstance(arg, ast.Constant) and isinstance(arg.value, str) and not arg.value.startswith("."):
            self._import(arg.value, rel, node.lineno, search, queue)
        else:
            self.dynamic.append({"importer": rel, "line": node.lineno, "expr": ast.unparse(node)[:90]})

    def _string(self, value: str, rel: str, line: int):
        if _ABS_PATH.match(value):
            self.abs_paths.append({"importer": rel, "line": line, "value": value[:100]})
        s = value.replace("\\", "/").strip()
        if not s or " " in s or len(s) > 200 or not s.lower().endswith(_STRING_REF_EXT):
            return
        targets = []
        for cand in (s, f"scripts/{s}", f"gui/{s}"):
            if os.path.isfile(os.path.join(self.root, cand)):
                targets.append(cand)
                break
        if not targets and "/" not in s:
            hits = self._basenames.get(s.lower(), [])
            if len(hits) == 1:
                targets = hits
        if targets:
            self.string_refs.append({"ref": s, "importer": rel, "line": line, "target": targets[0]})

    # ---- the crawl -------------------------------------------------------------------------
    def run(self) -> "Closure":
        self._index_basenames()
        queue: deque = deque()
        for entry in self.entries:
            if not os.path.isfile(os.path.join(self.root, entry)):
                self.errors.append({"file": entry, "error": "entry point not found"})
                continue
            self._add(entry, None, queue)
        while queue:
            self._scan(queue.popleft(), queue)
        for ref in self.string_refs:
            ref["in_closure"] = ref["target"] in self.files
        return self

    def report(self) -> dict:
        size = {rel: os.path.getsize(os.path.join(self.root, rel)) for rel in self.files}
        by_top: dict = {}
        for rel, n in size.items():
            top = rel.split("/")[0] if "/" in rel else "(root)"
            slot = by_top.setdefault(top, {"files": 0, "bytes": 0})
            slot["files"] += 1
            slot["bytes"] += n
        seen, refs = set(), []
        for ref in self.string_refs:
            key = (ref["importer"], ref["target"])
            if key not in seen:
                seen.add(key)
                refs.append(ref)
        distinct_abs = sorted({a["value"] for a in self.abs_paths})
        return {
            "entries": self.entries,
            "files": sorted(self.files),
            "via": dict(sorted(self.files.items())),
            "bytes": sum(size.values()),
            "by_top": by_top,
            "lazy_imports": self.lazy_imports,
            "third_party": {k: self.third_party[k] for k in sorted(self.third_party)},
            "stdlib": sorted(self.stdlib),
            "namespace_dirs": sorted(self.namespace),
            "unresolved": self.unresolved,
            "dynamic": self.dynamic,
            "string_refs": refs,
            "abs_paths": distinct_abs,
            "path_widened": dict(sorted(self.path_widened.items())),
            "pruned": {k: sorted(set(v)) for k, v in sorted(self.pruned.items())},
            "errors": self.errors,
        }


def compute(root: str = ROOT, entries=DEFAULT_ENTRIES, prune=None) -> dict:
    return Closure(root, entries, prune).run().report()


def requirements(report: dict) -> list:
    """Pinned lines for the third-party packages of a report. MetaTrader5 exists for Windows only."""
    lines = []
    for top, info in report["third_party"].items():
        if not info["dist"] or not info["version"]:
            lines.append(f"# top-level module {top!r}: no installed distribution to pin")
            continue
        line = f"{info['dist']}=={info['version']}"
        if info["dist"].lower() == "metatrader5":
            line += '; sys_platform == "win32"'
        lines.append(line)
    return sorted(set(lines), key=str.lower)


_RSS_PROBE = (
    "import importlib, json, sys\n"
    "import psutil\n"
    "p = psutil.Process()\n"
    "out = [['bare', p.memory_info().rss]]\n"
    "for name in sys.argv[1:]:\n"
    "    importlib.import_module(name)\n"
    "    out.append([name, p.memory_info().rss])\n"
    "print('RSS-JSON ' + json.dumps(out))\n")


def import_cost(names, timeout: float = 120.0) -> list:
    """[(label, resident MB after the import, MB it added)] for a fresh `python -I` that imports `names`
    one after another (the order matters: a package pays only for what an earlier one did not load).
    Needs psutil, which the live layer needs anyway. Returns [] when the probe cannot run."""
    try:
        p = subprocess.run([sys.executable, "-I", "-X", "utf8", "-c", _RSS_PROBE, *names], capture_output=True,
                           text=True, encoding="utf-8", errors="replace", timeout=timeout)
    except (OSError, subprocess.SubprocessError):
        return []
    for line in p.stdout.splitlines():
        if line.startswith("RSS-JSON "):
            rows, prev, out = json.loads(line[len("RSS-JSON "):]), 0.0, []
            for label, rss in rows:
                mb = rss / 2 ** 20
                out.append((label, mb, mb - prev if prev else mb))
                prev = mb
            return out
    return []


def render_import_cost(report: dict) -> str:
    order = sorted(report["third_party"], key=lambda n: (n != "numpy", n.lower()))
    rows = import_cost(order)
    if not rows:
        return "import cost: the probe could not run (psutil missing?)"
    return "resident memory of one process, MB (after the import; +what it added):\n" + "\n".join(
        f"  {label:14s} {mb:6.0f}  +{add:.0f}" for label, mb, add in rows)


def render(report: dict) -> str:
    out = [f"entry points: {len(report['entries'])}; closure: {len(report['files'])} files, "
           f"{report['bytes'] / 1024:.0f} KB; lazy imports met: {report['lazy_imports']}"]
    for top, slot in sorted(report["by_top"].items()):
        out.append(f"  {top:16s} {slot['files']:4d} files {slot['bytes'] / 1024:8.0f} KB")
    out.append(f"third-party ({len(report['third_party'])}):")
    for top, info in report["third_party"].items():
        out.append(f"  {top} -> {info['dist']}=={info['version']}  needed by {', '.join(info['importers'][:3])}"
                   + (" ..." if len(info["importers"]) > 3 else ""))
    out.append(f"stdlib modules used: {len(report['stdlib'])}")
    if report["namespace_dirs"]:
        out.append("namespace folders (no __init__.py): " + ", ".join(report["namespace_dirs"]))
    if report["path_widened"]:
        out.append("files that put script folders on sys.path themselves (their search was widened): "
                   + ", ".join(f"{k} (+{'/'.join(v)})" for k, v in report["path_widened"].items()))
    if report["pruned"]:
        out.append("imports CUT on purpose (a decision, with a reason in the manifest): "
                   + ", ".join(f"{k} ({len(v)} sites)" for k, v in report["pruned"].items()))
    out.append(f"UNRESOLVED imports: {len(report['unresolved'])}")
    for u in report["unresolved"]:
        out.append(f"  {u['importer']}:{u['line']}  {u['module']}")
    out.append(f"DYNAMIC imports (a human must check): {len(report['dynamic'])}")
    for d in report["dynamic"]:
        out.append(f"  {d['importer']}:{d['line']}  {d['expr']}")
    missing = [r for r in report["string_refs"] if not r["in_closure"]]
    out.append(f"files launched by name: {len(report['string_refs'])}, NOT in the closure: {len(missing)}")
    for r in missing:
        out.append(f"  {r['importer']}:{r['line']}  {r['ref']} -> {r['target']}")
    out.append(f"absolute paths written into the closure's strings: {len(report['abs_paths'])}")
    for v in report["abs_paths"][:40]:
        out.append(f"  {v}")
    if report["errors"]:
        out.append(f"ERRORS: {len(report['errors'])}")
        for e in report["errors"]:
            out.append(f"  {e['file']}: {e['error']}")
    return "\n".join(out)


def failed(report: dict) -> bool:
    return bool(report["errors"] or report["unresolved"])


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--entry", action="append", help="entry point (repeatable); default: the live layer")
    ap.add_argument("--root", default=ROOT)
    ap.add_argument("--json", metavar="PATH", help="write the report as JSON")
    ap.add_argument("--requirements", action="store_true", help="print the pinned third-party lines")
    ap.add_argument("--import-cost", action="store_true", help="resident memory each third-party import adds")
    ap.add_argument("--self-test", action="store_true")
    args = ap.parse_args(argv)
    if args.self_test:
        return self_test()
    report = compute(args.root, args.entry or DEFAULT_ENTRIES)
    if args.json:
        with open(args.json, "w", encoding="utf-8") as fh:
            json.dump(report, fh, ensure_ascii=False, indent=1, sort_keys=True)
    if args.requirements:
        print("\n".join(requirements(report)))
    elif args.import_cost:
        print(render_import_cost(report))
    else:
        print(render(report))
    return 1 if failed(report) else 0


def _tree(root: str, files: dict):
    for rel, text in files.items():
        path = os.path.join(root, *rel.split("/"))
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(text)


def self_test() -> int:
    bad, n = [], [0]

    def check(name, cond):
        n[0] += 1
        if not cond:
            bad.append(name)

    files = {
        "pkg/__init__.py": "",
        "pkg/a.py": ("import pkg.sub.b\nfrom pkg import c\nfrom . import d\nfrom .e import thing\n"
                     "from pkg.sub import b as bb\n"),
        "pkg/c.py": "",
        "pkg/d.py": "import json\nimport pip\nimport no_such_module_anywhere\n",
        "pkg/e.py": "def thing():\n    import pkg.lazy\n",
        "pkg/lazy.py": "",
        "pkg/sub/__init__.py": "import pkg.cycle_a\n",
        "pkg/sub/b.py": "from .. import f\nfrom ..g import h\n",
        "pkg/f.py": "",
        "pkg/g.py": "h = 1\n",
        "pkg/cycle_a.py": "import pkg.cycle_b\n",
        "pkg/cycle_b.py": "import pkg.cycle_a\n",
        "pkg/tc.py": ("from typing import TYPE_CHECKING\nif TYPE_CHECKING:\n    import pkg.never\n"
                      "else:\n    import pkg.elsebranch\n"),
        "pkg/never.py": "",
        "pkg/elsebranch.py": "",
        "pkg/dyn.py": ("import importlib\nimportlib.import_module('pkg.viadyn')\n"
                       "importlib.import_module(name)\n__import__('pkg.viaimp')\n"),
        "pkg/viadyn.py": "",
        "pkg/viaimp.py": "",
        "scripts/tool.py": ("import helper\nimport os.path as osp\n"
                            "'''scripts/never_ref.py'''\nX = 'C:/Somewhere/x'\n"),
        "scripts/helper.py": "import nsdir.mod\n",
        "nsdir/mod.py": "",
        "scripts/launcher.py": ("import subprocess\nsubprocess.Popen(['py', 'worker.py'])\n"
                                "R = 'scripts/other.ps1'\nQ = 'nowhere.py'\n"),
        "scripts/worker.py": "",
        "scripts/other.ps1": "# not python\n",
        "scripts/broken.py": "def (:\n",
        "scripts/never_ref.py": "",
        "gui/ui.py": ("import sys, os\nR = 'x'\nfor p in (R, os.path.join(R, 'scripts')):\n"
                      "    sys.path.insert(0, p)\nimport helper2\n"),
        "scripts/helper2.py": "",
        "pkg/nopath.py": "import helper3\n",
        "scripts/helper3.py": "",
        "pkg/lazyuser.py": "def f():\n    from pkg import heavy\n    from pkg import heavy_other\n",
        "pkg/heavy_other.py": "",
        "pkg/heavy.py": "import pkg.heavy_dep\n",
        "pkg/heavy_dep.py": "",
    }
    with tempfile.TemporaryDirectory() as td:
        _tree(td, files)
        c = Closure(td, ["pkg/a.py", "scripts/tool.py", "scripts/launcher.py", "scripts/broken.py",
                         "pkg/tc.py", "pkg/dyn.py", "scripts/not_there.py", "gui/ui.py",
                         "pkg/nopath.py"]).run()
        rep = c.report()
        got = set(rep["files"])
        # absolute, from-import-as-submodule, relative one and two dots, parents' __init__
        for must in ("pkg/__init__.py", "pkg/a.py", "pkg/sub/__init__.py", "pkg/sub/b.py", "pkg/c.py",
                     "pkg/d.py", "pkg/e.py", "pkg/f.py", "pkg/g.py"):
            check(f"missing {must}", must in got)
        check("lazy import inside a function is needed", "pkg/lazy.py" in got)
        check("cycle terminates and both sides are in", {"pkg/cycle_a.py", "pkg/cycle_b.py"} <= got)
        check("TYPE_CHECKING body is not runtime", "pkg/never.py" not in got)
        check("else branch of TYPE_CHECKING is runtime", "pkg/elsebranch.py" in got)
        check("constant import_module and __import__ are followed",
              {"pkg/viadyn.py", "pkg/viaimp.py"} <= got)
        check("a computed import_module is reported, not guessed",
              [d["importer"] for d in rep["dynamic"]] == ["pkg/dyn.py"])
        check("script folder leads the path (flat sibling import)", "scripts/helper.py" in got)
        check("namespace folder module is found", "nsdir/mod.py" in got)
        check("namespace folder is named", "nsdir" in rep["namespace_dirs"])
        check("a docstring mention is not a string reference", "scripts/never_ref.py" not in got
              and all(r["target"] != "scripts/never_ref.py" for r in rep["string_refs"]))
        refs = {r["ref"]: r for r in rep["string_refs"]}
        check("a launched-by-name python file is a reference outside the closure",
              refs.get("worker.py", {}).get("in_closure") is False)
        check("a launched-by-name powershell file is a reference", "scripts/other.ps1" in
              {r["target"] for r in rep["string_refs"]})
        check("a name that matches no file is not a reference", "nowhere.py" not in refs)
        # stdlib, third-party and unresolved are three different answers
        check("stdlib is not unresolved", "json" in rep["stdlib"] and "os" in rep["stdlib"])
        check("an installed package is third-party with a version",
              rep["third_party"].get("pip", {}).get("version") not in (None, ""))
        check("a file that widens sys.path itself finds a script-folder module",
              "scripts/helper2.py" in got and rep["path_widened"].get("gui/ui.py") == ["scripts"])
        check("a file with no sys.path of its own does NOT see another folder's module",
              "scripts/helper3.py" not in got
              and any(u["module"] == "helper3" and u["importer"] == "pkg/nopath.py" for u in rep["unresolved"]))
        check("an unknown module is unresolved",
              sorted(u["module"] for u in rep["unresolved"]) == ["helper3", "no_such_module_anywhere"])
        check("the unresolved record names file and line",
              any(u["module"] == "no_such_module_anywhere" and u["importer"] == "pkg/d.py"
                  and u["line"] == 3 for u in rep["unresolved"]))
        check("a syntax error is an error, not silence",
              any(e["file"] == "scripts/broken.py" and "SyntaxError" in e["error"] for e in rep["errors"]))
        check("a missing entry point is an error",
              any(e["file"] == "scripts/not_there.py" for e in rep["errors"]))
        check("absolute path is listed", rep["abs_paths"] == ["C:/Somewhere/x"])
        check("failed() sees unresolved and errors", failed(rep))
        check("lazy imports are counted", rep["lazy_imports"] >= 1)
        check("requirements pins an installed dist", any(l.lower().startswith("pip==") for l in requirements(rep)))
        check("report text names the unresolved import", "no_such_module_anywhere" in render(rep))
        # the memory probe: bare first, each import after it, numbers that grow with what was loaded
        try:
            import psutil  # noqa: F401
            cost = import_cost(["json", "decimal"])
            check("the memory probe answers: bare, then one row per import",
                  [r[0] for r in cost] == ["bare", "json", "decimal"] and cost[0][1] > 5)
            check("every row is cumulative (an import never lowers the resident size by much)",
                  all(cost[i + 1][1] >= cost[i][1] - 2 for i in range(len(cost) - 1)))
        except ImportError:
            print("  (psutil is not installed here: the memory probe checks were skipped)")
        check("the memory probe of an unimportable name answers nothing, not a guess",
              import_cost(["no_such_module_anywhere"]) == [])
        # a clean tree passes
        clean = Closure(td, ["pkg/c.py"]).run().report()
        check("a clean entry has nothing unresolved", not failed(clean) and clean["files"] == ["pkg/c.py"])
        # running the same crawl twice gives the same answer
        check("deterministic", Closure(td, ["pkg/a.py"]).run().report()
              == Closure(td, ["pkg/a.py"]).run().report())
        # a cut import: the module and what only it needs are out, and the cut is reported
        full = Closure(td, ["pkg/lazyuser.py"]).run().report()
        cut = Closure(td, ["pkg/lazyuser.py"], {"pkg.heavy": "a reason"}).run().report()
        check("without a cut the lazy import brings the heavy module and its dependency",
              {"pkg/heavy.py", "pkg/heavy_dep.py"} <= set(full["files"]) and not full["pruned"])
        check("with a cut neither the module nor its dependency is in",
              not ({"pkg/heavy.py", "pkg/heavy_dep.py"} & set(cut["files"])) and "pkg/lazyuser.py" in cut["files"])
        check("a cut on pkg.heavy does not eat a neighbour that merely starts with the same letters",
              "pkg/heavy_other.py" in cut["files"])
        check("the cut is reported with its site", cut["pruned"] == {"pkg.heavy": ["pkg/lazyuser.py:2"]})
        check("a cut that matches nothing is simply absent from the report",
              Closure(td, ["pkg/c.py"], {"pkg.heavy": "x"}).run().report()["pruned"] == {})
    if bad:
        print("SELF-TEST FAILED:")
        for b in bad:
            print("  -", b)
        return 1
    print(f"vps_import_closure self-test: OK ({n[0]} checks)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
