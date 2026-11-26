# -*- coding: utf-8 -*-
"""T-550 phase 3 (b): the install package of the live layer for the thin VPS.

    python -X utf8 scripts/vps_pack.py --check                  # plan only: closure, includes, name references, secrets scan
    python -X utf8 scripts/vps_pack.py --build [--out DIR] [--cards-dir DIR] [--stamp ISO]
    python -X utf8 scripts/vps_pack.py --verify PKG.zip|DIR     # every file against the manifest hashes, and the secrets scan again
    python -X utf8 scripts/vps_pack.py --list PKG.zip
    python -X utf8 scripts/vps_pack.py --probe PKG.zip|DIR      # import every module under `python -I`, outside the tree
    python -X utf8 scripts/vps_pack.py --self-test

The package is a zip: the files of the live layer at their repository paths (so unzipping into an
app folder reproduces the layout), MANIFEST.json (path, size, sha256 of every file, the pinned
third-party packages, the source commit) and requirements-live.txt. What goes in is decided by
deploy/vps/manifest.yaml plus the import closure of its entry points (vps_import_closure.py);
the same inputs give the same bytes (sorted members, a fixed timestamp, one compression level).

THE REFUSALS, each of them a whole-build failure and not a warning:
  * a secret: a file name that says password/secret/credential, a private key, a known token shape,
    a JSON/YAML key named password, passwd, secret, token or api_key (any case and separators),
    or a literal assigned to such a name in code. Config cards are packed only from --cards-dir,
    after their login numbers are stripped, and run through the same scan;
  * an unresolved import or a file that does not parse in the closure;
  * a file launched BY NAME from packaged code (a python string, or a packaged .ps1) that is
    neither in the package nor listed under `unpackaged` with a reason of at least 40 characters;
  * an `include` pattern that matches nothing (a typo would otherwise ship a package without it).
Nothing here touches the network, a terminal, a bot or anything outside the tree and a temp folder."""

from __future__ import annotations

import argparse
import ast
import datetime as dt
import fnmatch
import glob
import hashlib
import importlib.util
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import vps_import_closure as IC  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MANIFEST_PATH = os.path.join(ROOT, "deploy", "vps", "manifest.yaml")
FORMAT = 1
ZIP_DATE = (1980, 1, 1, 0, 0, 0)
MIN_REASON = 40

#: a key or a variable carries a credential when its name, lower-cased and without - _ and spaces, holds one of these
FORBIDDEN = ("password", "passwd", "secret", "token", "apikey")
_BAD_NAME_FILES = ("password", "passwd", "secret", "credential", "id_rsa", "id_ed25519")
_BAD_EXT = (".pem", ".key", ".pfx", ".p12", ".ppk", ".kdbx")
_TOKEN_SHAPES = (
    (re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"), "a private key block"),
    (re.compile(r"\bghp_[A-Za-z0-9]{30,}"), "a GitHub token"),
    (re.compile(r"\bgithub_pat_[A-Za-z0-9_]{30,}"), "a GitHub token"),
    (re.compile(r"\bsk-[A-Za-z0-9_-]{20,}"), "an API key (sk-)"),
    (re.compile(r"\bAKIA[0-9A-Z]{16}\b"), "an AWS access key id"),
    (re.compile(r"\bxox[baprs]-[A-Za-z0-9-]{10,}"), "a Slack token"),
    (re.compile(r"\bAIza[0-9A-Za-z_-]{30,}"), "a Google API key"),
    (re.compile(r"ConvertTo-SecureString\s+[\"'][^\"']+[\"']\s+-AsPlainText", re.I), "a plain-text secure string"),
)
_ASSIGN = re.compile(
    r"""(?ix)(?P<key>[\w.\-]*(?:password|passwd|secret|token|api[_\-]?key)[\w.\-]*)
        ["']?\s*(?:=|:)\s*(?P<val>["'][^"'\r\n]+["']|[^\s,;#}\r\n]+)""")
_CODE_LIKE = (".ps1", ".cmd", ".bat", ".sh", ".js", ".html", ".css", ".md")
_PLACEHOLDER = re.compile(r"<[^>]*>|\$\{[^}]*\}|%[^%]*%|\*+|x+|\.+|-+")
_PLACEHOLDER_WORDS = {"", "changeme", "change-me", "todo", "tbd", "none", "null", "your-password-here", "env"}


class PackError(Exception):
    """The build must not proceed; the message names every problem found, one per line."""


def _norm(name: str) -> str:
    return re.sub(r"[\s_\-]", "", str(name).lower())


def _bad_name(name: str) -> bool:
    n = _norm(name)
    return any(w in n for w in FORBIDDEN)


def _placeholder(value: str) -> bool:
    t = str(value).strip().strip("\"'").strip().lower()
    return t in _PLACEHOLDER_WORDS or bool(_PLACEHOLDER.fullmatch(t)) or t.startswith(("env:", "$env:"))


def _walk_keys(obj, path=""):
    if isinstance(obj, dict):
        for k, v in obj.items():
            p = f"{path}.{k}" if path else str(k)
            yield str(k), p
            yield from _walk_keys(v, p)
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            yield from _walk_keys(v, f"{path}[{i}]")


def _literal_secret(node) -> bool:
    return isinstance(node, ast.Constant) and isinstance(node.value, str) and not _placeholder(node.value)


def _scan_python(text: str) -> list:
    try:
        tree = ast.parse(text)
    except SyntaxError:
        return _scan_text(text, quoted_only=True)
    hits = []
    for node in ast.walk(tree):
        if isinstance(node, (ast.Assign, ast.AnnAssign, ast.AugAssign)) and getattr(node, "value", None) is not None:
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            for t in targets:
                name = t.id if isinstance(t, ast.Name) else t.attr if isinstance(t, ast.Attribute) else None
                if name and _bad_name(name) and _literal_secret(node.value):
                    hits.append(f"line {node.lineno}: a literal is assigned to {name!r}")
        elif isinstance(node, ast.Dict):
            for k, v in zip(node.keys, node.values):
                if isinstance(k, ast.Constant) and isinstance(k.value, str) and _bad_name(k.value) and _literal_secret(v):
                    hits.append(f"line {k.lineno}: the dict key {k.value!r} holds a literal")
        elif isinstance(node, ast.keyword):
            if node.arg and _bad_name(node.arg) and _literal_secret(node.value):
                hits.append(f"line {node.value.lineno}: the argument {node.arg}= is a literal")
    return hits


def _scan_text(text: str, quoted_only: bool) -> list:
    hits = []
    for no, line in enumerate(text.splitlines(), 1):
        for m in _ASSIGN.finditer(line):
            val = m.group("val")
            quoted = val[:1] in ("'", '"')
            if quoted_only and not quoted:
                continue
            if not _placeholder(val):
                hits.append(f"line {no}: {m.group('key')!r} is given a value")
                break
    return hits


def scan_secrets(rel: str, data: bytes) -> list:
    """Reasons this file must not be packaged (empty list = clean). `rel` is the path inside the package."""
    low = rel.lower().replace("\\", "/")
    name = low.rsplit("/", 1)[-1]
    reasons = []
    if any(w in name for w in _BAD_NAME_FILES) or name.endswith(_BAD_EXT) or name == ".env" or name.startswith(".env."):
        reasons.append("the file NAME says it is a credential")
    if b"\0" in data[:4096]:
        return reasons
    text = data.decode("utf-8", errors="replace")
    for rx, what in _TOKEN_SHAPES:
        if rx.search(text):
            reasons.append(f"the content holds {what}")
    ext = os.path.splitext(name)[1]
    if ext == ".json":
        try:
            for k, p in _walk_keys(json.loads(text)):
                if _bad_name(k):
                    reasons.append(f"the JSON key {p!r} names a credential")
        except ValueError:
            reasons += _scan_text(text, quoted_only=False)
    elif ext in (".yaml", ".yml"):
        try:
            import yaml
            for doc in yaml.safe_load_all(text):
                for k, p in _walk_keys(doc):
                    if _bad_name(k):
                        reasons.append(f"the YAML key {p!r} names a credential")
        except Exception:  # noqa: BLE001 - an unreadable YAML is scanned as text
            reasons += _scan_text(text, quoted_only=False)
    elif ext == ".py":
        reasons += _scan_python(text)
    else:
        reasons += _scan_text(text, quoted_only=ext in _CODE_LIKE)
    return reasons


# ---- manifest -------------------------------------------------------------------------------
def load_manifest(path: str = MANIFEST_PATH) -> dict:
    import yaml
    with open(path, encoding="utf-8") as fh:
        m = yaml.safe_load(fh)
    problems = []
    if not isinstance(m, dict) or m.get("format") != FORMAT:
        problems.append(f"manifest: `format: {FORMAT}` expected")
        raise PackError("\n".join(problems))
    for key in ("name", "python"):
        if not isinstance(m.get(key), str) or not m[key].strip():
            problems.append(f"manifest: `{key}` must be a non-empty string")
    if not isinstance(m.get("entry_points"), list) or not m["entry_points"]:
        problems.append("manifest: `entry_points` must be a non-empty list")
    for key in ("include", "exclude"):
        if not isinstance(m.get(key, []), list):
            problems.append(f"manifest: `{key}` must be a list")
    for key in ("unpackaged", "prune_imports"):
        sect = m.get(key) or {}
        if not isinstance(sect, dict):
            problems.append(f"manifest: `{key}` must be a mapping of name -> reason")
            continue
        for k, why in sect.items():
            if not isinstance(why, str) or len(why.strip()) < MIN_REASON:
                problems.append(f"manifest: {key} {k!r} needs a reason of at least {MIN_REASON} characters")
        m[key] = sect
    if problems:
        raise PackError("\n".join(problems))
    m.setdefault("include", [])
    m.setdefault("exclude", [])
    return m


# ---- the plan --------------------------------------------------------------------------------
def _rel(root, path):
    return os.path.relpath(path, root).replace(os.sep, "/")


def _expand(root: str, pattern: str) -> list:
    pat = pattern.replace("\\", "/")
    hits = glob.glob(os.path.join(root, *pat.split("/")), recursive=True)
    return sorted(_rel(root, h) for h in hits if os.path.isfile(h))


def _excluded(rel: str, patterns) -> bool:
    return any(fnmatch.fnmatch(rel, p) or fnmatch.fnmatch("/" + rel, p) for p in patterns)


def _strip_ps_comments(text: str) -> str:
    text = re.sub(r"<#.*?#>", "", text, flags=re.S)
    return "\n".join(ln for ln in text.splitlines() if not ln.lstrip().startswith("#"))


def _ps1_refs(root: str, rel: str, index: dict) -> list:
    """Script files a packaged .ps1 names (comments ignored); a bare name counts only when it is unique."""
    with open(os.path.join(root, rel), encoding="utf-8-sig", errors="replace") as fh:
        text = _strip_ps_comments(fh.read())
    out = []
    for tok in sorted(set(re.findall(r"[\w.\-/\\]+\.(?:py|ps1|cmd|bat)\b", text, flags=re.I))):
        s = tok.replace("\\", "/")
        base = s.rsplit("/", 1)[-1].lower()
        hits = index.get(base, [])
        target = s if os.path.isfile(os.path.join(root, *s.split("/"))) else (hits[0] if len(hits) == 1 else None)
        if target and target != rel:
            out.append({"ref": s, "importer": rel, "target": target})
    return out


def plan(root: str = ROOT, manifest_path: str = MANIFEST_PATH, manifest: dict | None = None) -> dict:
    """What would be packed: {'members': {arcname: (source path, kind)}, 'closure': report, 'refs': [...]}.
    Raises PackError listing every problem. Reads files; writes nothing."""
    m = manifest or load_manifest(manifest_path)
    problems = []
    report = IC.compute(root, m["entry_points"], m["prune_imports"])
    for k in sorted(set(m["prune_imports"]) - set(report["pruned"])):
        problems.append(f"manifest: prune_imports {k!r} cuts no import any more - remove the line")
    for e in report["errors"]:
        problems.append(f"closure: {e['file']}: {e['error']}")
    for u in report["unresolved"]:
        problems.append(f"closure: unresolved import {u['module']!r} at {u['importer']}:{u['line']}")
    members = {}
    for rel in report["files"]:
        if not _excluded(rel, m["exclude"]):
            members[rel] = (os.path.join(root, *rel.split("/")), "closure")
    for pattern in m["include"]:
        hits = [h for h in _expand(root, pattern) if not _excluded(h, m["exclude"])]
        if not hits:
            problems.append(f"include pattern matches nothing: {pattern!r}")
        for h in hits:
            members.setdefault(h, (os.path.join(root, *h.split("/")), "include"))
    # names launched from packaged code: python strings (the closure's own) and packaged .ps1 files
    index = IC.basename_index(root)
    refs = [dict(r) for r in report["string_refs"]]
    for rel in sorted(members):
        if rel.lower().endswith(".ps1"):
            refs += _ps1_refs(root, rel, index)
    declared = set(m["unpackaged"])
    seen = set()
    for r in refs:
        key = (r["importer"], r["target"])
        if key in seen:
            continue
        seen.add(key)
        if r["target"] in members or r["target"] in declared or r["ref"] in declared:
            continue
        problems.append(f"{r['importer']} launches {r['ref']!r} by name ({r['target']}): "
                        f"not in the package and not listed under `unpackaged`")
    stale = sorted(k for k in declared if not any(k in (r["target"], r["ref"]) for r in refs))
    for k in stale:
        problems.append(f"manifest: unpackaged {k!r} is named by no packaged file any more - remove the line")
    if problems:
        raise PackError("\n".join(problems))
    return {"members": members, "closure": report, "refs": refs, "manifest": m}


def _cards_members(cards_dir: str, m: dict) -> dict:
    """{arcname: bytes} for the sanitized cards and autostart.json, or PackError."""
    cfg = m.get("cards") or {}
    strip = set(cfg.get("strip_keys") or [])
    pattern = cfg.get("glob") or "live_family_*.json"
    files = sorted(glob.glob(os.path.join(cards_dir, pattern)))
    if not files:
        raise PackError(f"cards: no file matches {pattern!r} in {cards_dir}")

    def strip_keys(obj):
        if isinstance(obj, dict):
            return {k: strip_keys(v) for k, v in obj.items() if k not in strip}
        if isinstance(obj, list):
            return [strip_keys(v) for v in obj]
        return obj

    out = {}
    for f in files:
        with open(f, encoding="utf-8") as fh:
            card = strip_keys(json.load(fh))
        out["cards/" + os.path.basename(f)] = (json.dumps(card, ensure_ascii=False, indent=1, sort_keys=True) + "\n").encode("utf-8")
    auto = os.path.join(cards_dir, cfg.get("autostart") or "autostart.json")
    if os.path.isfile(auto):
        with open(auto, encoding="utf-8") as fh:
            doc = json.load(fh)
        for bot in doc.get("bots", []):
            bot["enabled"] = False
        doc["_package_note"] = ("every bot is OFF in this package: a bot is enabled on exactly one machine "
                                "at any time (docs/VPS_MIGRATION_PLAN.md section 6)")
        out["cards/autostart.json"] = (json.dumps(doc, ensure_ascii=False, indent=1, sort_keys=True) + "\n").encode("utf-8")
    return out


# ---- the build -------------------------------------------------------------------------------
def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def content_sha256(files: list) -> str:
    """One hash over the file list, independent of compression: lines 'sha256  size  path', sorted."""
    lines = sorted(f"{f['sha256']}  {f['size']}  {f['path']}" for f in files)
    return _sha("\n".join(lines).encode("utf-8"))


def _git(root: str, *args) -> str | None:
    try:
        p = subprocess.run(["git", *args], cwd=root, capture_output=True, text=True, encoding="utf-8",
                           errors="replace", timeout=60)
    except (OSError, subprocess.SubprocessError):
        return None
    return p.stdout.strip() if p.returncode == 0 else None


def _stamp(root: str, stamp: str | None) -> str:
    if stamp:
        return stamp
    epoch = os.environ.get("SOURCE_DATE_EPOCH")
    if epoch and epoch.isdigit():
        return dt.datetime.fromtimestamp(int(epoch), dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    iso = _git(root, "log", "-1", "--format=%cI")
    if iso:
        try:
            return dt.datetime.fromisoformat(iso).astimezone(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        except ValueError:
            pass
    return dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def build(root: str = ROOT, manifest_path: str = MANIFEST_PATH, out_dir: str | None = None,
          cards_dir: str | None = None, stamp: str | None = None) -> dict:
    """Build the zip and its sidecar. Returns {'zip', 'sha256', 'files', 'bytes'}; PackError on any refusal."""
    p = plan(root, manifest_path)
    m, report = p["manifest"], p["closure"]
    data = {}
    for arc, (src, kind) in p["members"].items():
        with open(src, "rb") as fh:
            data[arc] = (fh.read(), kind)
    reqs = "\n".join([f"# pinned from the interpreter the closure was computed on (python {sys.version_info[0]}.{sys.version_info[1]});"
                      " the VPS installs the same versions from the package's own wheels"] + IC.requirements(report)) + "\n"
    data["requirements-live.txt"] = (reqs.encode("utf-8"), "generated")
    if cards_dir:
        for arc, blob in _cards_members(cards_dir, m).items():
            data[arc] = (blob, "card")
    refused = []
    for arc in sorted(data):
        for why in scan_secrets(arc, data[arc][0]):
            refused.append(f"{arc}: {why}")
    if refused:
        raise PackError("SECRETS: the build is refused, nothing was written\n" + "\n".join(refused))
    files = [{"path": arc, "size": len(blob), "sha256": _sha(blob), "kind": kind}
             for arc, (blob, kind) in sorted(data.items())]
    tracked = [a for a, (_s, k) in p["members"].items() if k in ("closure", "include")]
    dirty = None
    if tracked:
        st = _git(root, "status", "--porcelain", "--", *tracked)
        dirty = None if st is None else bool(st.strip())
    manifest = {
        "format": FORMAT, "name": m["name"], "built_at": _stamp(root, stamp),
        "source_commit": _git(root, "rev-parse", "HEAD"), "dirty": dirty, "python": m["python"],
        "entry_points": m["entry_points"],
        "closure": {"files": len(report["files"]), "bytes": report["bytes"],
                    "third_party": report["third_party"], "abs_paths": report["abs_paths"]},
        "unpackaged": m["unpackaged"], "prune_imports": m["prune_imports"],
        "secrets_scan": {"files_scanned": len(data), "refused": 0},
        "files": files, "content_sha256": content_sha256(files),
    }
    blob = (json.dumps(manifest, ensure_ascii=False, indent=1, sort_keys=True) + "\n").encode("utf-8")
    out_dir = out_dir or os.path.join(root, "logs", "vps_pack")
    os.makedirs(out_dir, exist_ok=True)
    day = manifest["built_at"][:10]
    zpath = os.path.join(out_dir, f"{m['name']}-{day}.zip")
    tmp = zpath + ".tmp"
    with zipfile.ZipFile(tmp, "w") as zf:
        for arc, (payload, _kind) in sorted(data.items()) + [("MANIFEST.json", (blob, "manifest"))]:
            info = zipfile.ZipInfo(arc, ZIP_DATE)
            info.create_system = 3
            info.external_attr = 0o100644 << 16
            zf.writestr(info, payload, compress_type=zipfile.ZIP_DEFLATED, compresslevel=9)
    os.replace(tmp, zpath)
    with open(zpath, "rb") as fh:
        digest = _sha(fh.read())
    with open(zpath + ".sha256", "w", encoding="utf-8", newline="\n") as fh:
        fh.write(f"{digest}  {os.path.basename(zpath)}\n")
    problems = verify(zpath)
    if problems:
        for leftover in (zpath, zpath + ".sha256"):      # a package that does not verify must not stay on disk
            if os.path.exists(leftover):
                os.remove(leftover)
        raise PackError("the package just built does not verify:\n" + "\n".join(problems))
    return {"zip": zpath, "sha256": digest, "files": len(files), "bytes": os.path.getsize(zpath),
            "content_sha256": manifest["content_sha256"], "dirty": dirty}


# ---- verify ----------------------------------------------------------------------------------
def _read_package(path: str):
    """({arcname: bytes}, problems) for a zip or an unpacked folder."""
    out, problems = {}, []
    if os.path.isdir(path):
        for dirpath, dirnames, filenames in os.walk(path):
            dirnames[:] = [d for d in dirnames if d != "__pycache__"]
            for fn in filenames:
                full = os.path.join(dirpath, fn)
                with open(full, "rb") as fh:
                    out[_rel(path, full)] = fh.read()
        return out, problems
    try:
        with zipfile.ZipFile(path) as zf:
            bad = zf.testzip()
            if bad:
                problems.append(f"zip: member {bad} fails its CRC")
            for info in zf.infolist():
                n = info.filename
                if n.startswith("/") or ".." in n.split("/") or ":" in n.split("/")[0]:
                    problems.append(f"zip: member name {n!r} would unpack outside its folder")
                    continue
                if not n.endswith("/"):
                    out[n] = zf.read(info)
    except (OSError, zipfile.BadZipFile) as exc:
        problems.append(f"zip: cannot read {path}: {exc}")
    return out, problems


def verify(path: str, strict: bool = True) -> list:
    """Problems found in a package (zip or unpacked folder); empty list = it matches its manifest.
    strict=False tolerates extra files (an installed tree has logs and caches the package never had)."""
    members, problems = _read_package(path)
    raw = members.pop("MANIFEST.json", None)
    if raw is None:
        return problems + ["MANIFEST.json is missing"]
    try:
        man = json.loads(raw.decode("utf-8"))
    except ValueError as exc:
        return problems + [f"MANIFEST.json does not parse: {exc}"]
    listed = {f["path"]: f for f in man.get("files", [])}
    if content_sha256(list(listed.values())) != man.get("content_sha256"):
        problems.append("MANIFEST.json: content_sha256 does not match its own file list")
    for arc, f in sorted(listed.items()):
        blob = members.get(arc)
        if blob is None:
            problems.append(f"missing: {arc}")
        elif len(blob) != f["size"] or _sha(blob) != f["sha256"]:
            problems.append(f"changed: {arc} (size {len(blob)} vs {f['size']}, sha256 differs)")
    if strict:
        for arc in sorted(set(members) - set(listed)):
            problems.append(f"extra: {arc} is not in the manifest")
    for arc in sorted(set(members) & set(listed)):
        for why in scan_secrets(arc, members[arc]):
            problems.append(f"SECRET: {arc}: {why}")
    return problems


# ---- the import probe ------------------------------------------------------------------------
_STUB = ('def __getattr__(name):\n'
         '    raise RuntimeError("MetaTrader5 stub of vps_pack --probe: nothing may talk to a terminal "\n'
         '                       "(touched " + name + ")")\n')

_PROBE = r'''
import importlib, json, os, sys
pkg, stub, mods = sys.argv[1], sys.argv[2], json.loads(sys.argv[3])
sys.path[:0] = [stub, pkg, os.path.join(pkg, "scripts"), os.path.join(pkg, "gui")]
res = {"__isolated__": "OK" if sys.flags.isolated else "FAIL not isolated"}
for name, rel in mods:
    try:
        mod = importlib.import_module(name)
        where = os.path.abspath(getattr(mod, "__file__", "") or "")
        want = os.path.abspath(os.path.join(pkg, *rel.split("/")))
        res[name] = "OK" if os.path.normcase(where) == os.path.normcase(want) else "WRONG FILE: " + where
    except BaseException as exc:
        res[name] = "FAIL " + type(exc).__name__ + ": " + str(exc)[:160]
print("PROBE-JSON " + json.dumps(res))
'''


def module_names(files) -> list:
    """[(module name, path)] for the .py files of a package: python_bridge dotted, scripts/ and gui/ flat."""
    out, flat = [], {}
    for rel in sorted(files):
        if not rel.endswith(".py"):
            continue
        parts = rel[:-3].split("/")
        if parts[0] in ("scripts", "gui") and len(parts) == 2:
            name = parts[1]
            if name in flat:
                raise PackError(f"two files would both import as {name!r}: {flat[name]} and {rel}")
            flat[name] = rel
        elif parts[-1] == "__init__":
            name = ".".join(parts[:-1])
        else:
            name = ".".join(parts)
        if name:
            out.append((name, rel))
    return out


def probe(path: str, timeout: float = 180.0) -> dict:
    """Unpack a package into a temp folder and import every module of it with `python -I`, from a
    working folder that is not the tree, with a stub for MetaTrader5. {module: 'OK' | 'FAIL ...'}."""
    problems = verify(path)
    if problems:
        raise PackError("refusing to probe a package that does not verify:\n" + "\n".join(problems[:10]))
    members, _ = _read_package(path)
    members.pop("MANIFEST.json", None)
    with tempfile.TemporaryDirectory(prefix="vps_probe_") as td:
        pkg, stub, cwd = (os.path.join(td, d) for d in ("pkg", "stub", "cwd"))
        for d in (pkg, stub, cwd):
            os.makedirs(d)
        for arc, blob in members.items():
            dest = os.path.join(pkg, *arc.split("/"))
            os.makedirs(os.path.dirname(dest), exist_ok=True)
            with open(dest, "wb") as fh:
                fh.write(blob)
        with open(os.path.join(stub, "MetaTrader5.py"), "w", encoding="utf-8") as fh:
            fh.write(_STUB)
        mods = module_names(members)
        p = subprocess.run([sys.executable, "-I", "-X", "utf8", "-c", _PROBE, pkg, stub, json.dumps(mods)],
                           cwd=cwd, capture_output=True, text=True, encoding="utf-8", errors="replace",
                           timeout=timeout)
        for line in p.stdout.splitlines():
            if line.startswith("PROBE-JSON "):
                res = json.loads(line[len("PROBE-JSON "):])
                if res.pop("__isolated__", "") != "OK":
                    raise PackError("the probe did not run under python -I: its answer would prove nothing")
                return res
        raise PackError(f"the probe printed no result (rc {p.returncode}): {p.stderr[-400:]}")


# ---- command line ----------------------------------------------------------------------------
def secret_hits(p: dict) -> list:
    """['arc: reason', ...] over the members of a plan (what a build would refuse on)."""
    out = []
    for arc, (src, _kind) in p["members"].items():
        with open(src, "rb") as fh:
            out += [f"{arc}: {why}" for why in scan_secrets(arc, fh.read())]
    return out


def render_plan(p: dict) -> str:
    kinds = {}
    for _arc, (_src, kind) in p["members"].items():
        kinds[kind] = kinds.get(kind, 0) + 1
    rep = p["closure"]
    kinds_txt = ", ".join(f"{v} {k}" for k, v in sorted(kinds.items()))
    pins = ", ".join(f"{v['dist']}=={v['version']}" for v in rep["third_party"].values())
    return "\n".join([
        f"package {p['manifest']['name']}: {len(p['members'])} files ({kinds_txt}), "
        f"closure {len(rep['files'])} python files {rep['bytes'] / 1024:.0f} KB",
        f"third-party: {pins}",
        f"left behind on purpose: {', '.join(p['manifest']['unpackaged']) or 'nothing'}",
        f"imports cut on purpose: {', '.join(f'{k} ({len(v)} sites)' for k, v in rep['pruned'].items()) or 'none'}",
        f"absolute paths in the closure's strings: {len(rep['abs_paths'])} ({', '.join(rep['abs_paths'][:6])})",
        f"secrets scan over {len(p['members'])} files: {len(secret_hits(p))} hits"])


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--check", action="store_true", help="plan only, nothing is written")
    ap.add_argument("--build", action="store_true")
    ap.add_argument("--verify", metavar="PKG")
    ap.add_argument("--list", metavar="ZIP")
    ap.add_argument("--probe", metavar="PKG")
    ap.add_argument("--manifest", default=MANIFEST_PATH)
    ap.add_argument("--out")
    ap.add_argument("--cards-dir")
    ap.add_argument("--stamp")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args(argv)
    try:
        if a.self_test:
            return self_test()
        if a.check:
            p = plan(ROOT, a.manifest)
            print(render_plan(p))
            leaks = secret_hits(p)
            if leaks:
                print("SECRETS:\n  " + "\n  ".join(leaks))
                return 1
            return 0
        if a.build:
            r = build(ROOT, a.manifest, a.out, a.cards_dir, a.stamp)
            print(f"built {r['zip']}\n  {r['files']} files, {r['bytes'] / 1024:.0f} KB, sha256 {r['sha256']}"
                  f"\n  content_sha256 {r['content_sha256']}, source dirty: {r['dirty']}")
            return 0
        if a.verify:
            problems = verify(a.verify)
            print("\n".join(problems) if problems else f"{a.verify}: matches its manifest")
            return 1 if problems else 0
        if a.list:
            members, problems = _read_package(a.list)
            man = json.loads(members["MANIFEST.json"].decode("utf-8"))
            for f in man["files"]:
                print(f"{f['size']:9d}  {f['sha256'][:12]}  {f['kind']:9s}  {f['path']}")
            print(f"{len(man['files'])} files, built {man['built_at']}, commit {man['source_commit']}, dirty {man['dirty']}")
            return 1 if problems else 0
        if a.probe:
            res = probe(a.probe)
            bad = {k: v for k, v in res.items() if v != "OK"}
            for k, v in bad.items():
                print(f"{k}: {v}")
            print(f"probe: {len(res) - len(bad)} of {len(res)} modules import under python -I outside the tree")
            return 1 if bad else 0
    except PackError as exc:
        print(str(exc))
        return 1
    ap.print_help()
    return 2


# ---- self-test -------------------------------------------------------------------------------
def _write(root, files):
    for rel, text in files.items():
        path = os.path.join(root, *rel.split("/"))
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(text)


_MANIFEST_OK = """format: 1
name: tiny
python: "3.10"
entry_points:
  - scripts/run.py
include:
  - scripts/tool.ps1
  - gui/static/page.html
unpackaged:
  scripts/lab_only.py: the laboratory's own script, it stays on the lab machine and the window hides its button
"""

_TREE = {
    "pkg/__init__.py": "",
    "pkg/core.py": "import json\nimport pip\nVALUE = json.dumps(1)\n",
    "scripts/run.py": ("import os\nimport sys\nsys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))\n"
                       "from pkg import core\nHELPER = os.path.join('scripts', 'tool.ps1')\nLAB = 'lab_only.py'\n"),
    "scripts/tool.ps1": "# calls nothing but itself\nWrite-Output 'hi'\n",
    "scripts/lab_only.py": "",
    "gui/static/page.html": "<html><body>ok</body></html>\n",
    "deploy/vps/manifest.yaml": _MANIFEST_OK,
}
_STAMP = "2026-01-01T00:00:00Z"


def _fresh(td, extra=None, manifest=None):
    root = os.path.join(td, "tree")
    shutil.rmtree(root, ignore_errors=True)
    files = dict(_TREE)
    files.update(extra or {})
    if manifest is not None:
        files["deploy/vps/manifest.yaml"] = manifest
    _write(root, files)
    return root, os.path.join(root, "deploy", "vps", "manifest.yaml")


def _add_include(manifest, rel):
    return manifest.replace("  - gui/static/page.html", f"  - gui/static/page.html\n  - {rel}")


def _rewrite(src, dst, edit=None, add=None):
    """Copy a zip, passing every member through edit(name, bytes) -> bytes | None (None drops it)."""
    with zipfile.ZipFile(src) as zi, zipfile.ZipFile(dst, "w") as zo:
        for info in zi.infolist():
            blob = zi.read(info)
            blob = edit(info.filename, blob) if edit else blob
            if blob is not None:
                zo.writestr(info, blob)
        for name, blob in (add or {}).items():
            zo.writestr(name, blob)


def self_test() -> int:
    bad, n = [], [0]

    def check(name, cond):
        n[0] += 1
        if not cond:
            bad.append(name)

    with tempfile.TemporaryDirectory() as td:
        out = os.path.join(td, "out")

        def refused(extra=None, manifest=None, word=None, **kw):
            root, mpath = _fresh(td, extra, manifest)
            try:
                build(root, mpath, out, stamp=_STAMP, **kw)
            except PackError as exc:
                return True if word is None else word in str(exc)
            return False

        root, mpath = _fresh(td)
        p = plan(root, mpath)
        check("closure and include both land", set(p["members"]) == {
            "scripts/run.py", "pkg/core.py", "pkg/__init__.py", "scripts/tool.ps1", "gui/static/page.html"})
        check("a file that is only named is NOT packaged", "scripts/lab_only.py" not in p["members"])
        # reproducible and verifying
        r1 = build(root, mpath, os.path.join(td, "out1"), stamp=_STAMP)
        r2 = build(root, mpath, os.path.join(td, "out2"), stamp=_STAMP)
        check("same inputs, same bytes", r1["sha256"] == r2["sha256"])
        check("the zip verifies", verify(r1["zip"]) == [])
        check("the sidecar names the zip's own hash",
              open(r1["zip"] + ".sha256", encoding="utf-8").read().split()[0] == r1["sha256"])
        with zipfile.ZipFile(r1["zip"]) as zf:      # closed at once: Windows will not delete an open file
            man = json.loads(zf.read("MANIFEST.json"))
            reqs = zf.read("requirements-live.txt").decode("utf-8")
            names = zf.namelist()
        check("requirements pin the third-party package the closure found", "\npip==" in reqs)
        check("the manifest keeps the stamp and the declared reason",
              man["built_at"] == _STAMP and "scripts/lab_only.py" in man["unpackaged"]
              and man["secrets_scan"]["files_scanned"] == len(man["files"]))
        check("members carry no directory entries and no pycache", all(not x.endswith("/") and "__pycache__" not in x
                                                                      for x in names))
        # tampering is seen, each kind separately
        z = os.path.join(td, "t.zip")
        _rewrite(r1["zip"], z, lambda nm, b: b + b"#" if nm == "pkg/core.py" else b)
        check("a changed file is reported", any(x.startswith("changed: pkg/core.py") for x in verify(z)))
        _rewrite(r1["zip"], z, lambda nm, b: b.replace(b"ok", b"no") if nm == "gui/static/page.html" else b)
        check("a change that keeps the size is still caught (the hash, not the length)",
              any(x.startswith("changed: gui/static/page.html") for x in verify(z)))
        _rewrite(r1["zip"], z, lambda nm, b: None if nm == "gui/static/page.html" else b)
        check("a missing file is reported", "missing: gui/static/page.html" in verify(z))
        _rewrite(r1["zip"], z, add={"sneaky.txt": b"x"})
        check("an extra file is reported when strict", any(x.startswith("extra: sneaky.txt") for x in verify(z)))
        check("an extra file is tolerated when lenient (an installed tree has logs)", verify(z, strict=False) == [])
        _rewrite(r1["zip"], z, lambda nm, b: b'{"password": "hunter2"}' if nm == "gui/static/page.html" else b)
        check("a secret put in after the build is caught by verify (and the changed hash too)",
              any("SECRET" in x for x in verify(z)) and any(x.startswith("changed:") for x in verify(z)))
        _rewrite(r1["zip"], z, lambda nm, b: b.replace(b'"content_sha256": "', b'"content_sha256": "0')
                 if nm == "MANIFEST.json" else b)
        check("a manifest whose own hash is wrong is reported", any("content_sha256" in x for x in verify(z)))
        _rewrite(r1["zip"], z, lambda nm, b: None if nm == "MANIFEST.json" else b)
        check("a package without MANIFEST.json is reported", "MANIFEST.json is missing" in verify(z))
        unp = os.path.join(td, "unp")
        with zipfile.ZipFile(r1["zip"]) as zf:
            zf.extractall(unp)
        check("an unpacked folder verifies", verify(unp) == [])
        with open(os.path.join(unp, "pkg", "core.py"), "a", encoding="utf-8") as fh:
            fh.write("# edited\n")
        check("an edited unpacked file is caught", any(x.startswith("changed: pkg/core.py") for x in verify(unp)))
        check("a nonexistent package is a problem, not a crash", verify(os.path.join(td, "no.zip")) != [])
        # the refusals: each one is a whole-build failure
        m_cfg = _add_include(_MANIFEST_OK, "gui/static/cfg.json")
        check("a refused build writes NOTHING (no zip, no sidecar, no temp file)",
              refused({"pkg/core.py": "PASSWORD = 'hunter2'\n"}, None, "is assigned")
              and not (os.path.isdir(out) and os.listdir(out)))
        check("a JSON key named password refuses the build",
              refused({"gui/static/cfg.json": '{"db": {"Pass-Word": "x"}}'}, m_cfg, "names a credential"))
        check("an api_key key refuses even with an empty value",
              refused({"gui/static/cfg.json": '{"API-Key": ""}'}, m_cfg, "names a credential"))
        check("a literal assigned to a credential name in code refuses",
              refused({"pkg/core.py": "PASSWORD = 'hunter2'\n"}, None, "is assigned"))
        check("placeholders in code do not refuse",
              not refused({"pkg/core.py": "PASSWORD = ''\nTOKEN = '<token>'\nx = dict(password=None)\n"}))
        check("reading a credential from a config is not a literal",
              not refused({"pkg/core.py": "cfg = {}\npw = cfg.get('password')\n"}))
        check("a dict literal with a credential key refuses",
              refused({"pkg/core.py": "CFG = {'secret': 'abc123'}\n"}, None, "dict key"))
        check("a keyword argument literal refuses",
              refused({"pkg/core.py": "login(password='abc123')\n"}, None, "argument password="))
        check("a quoted value in a script refuses",
              refused({"scripts/tool.ps1": "$token = 'abcdef123'\n"}, None, "given a value"))
        check("an unquoted PowerShell call is not a literal", not refused({"scripts/tool.ps1": "$token = Get-Token\n"}))
        check("a private key block refuses", refused({"scripts/tool.ps1": "-----BEGIN RSA PRIVATE KEY-----\n"}, None, "private key"))
        check("a GitHub token shape refuses",
              refused({"scripts/tool.ps1": "# " + "ghp_" + "a" * 36 + "\n"}, None, "GitHub"))
        check("a credential file name refuses",
              refused({"gui/static/passwords.txt": "nothing in it\n"}, _add_include(_MANIFEST_OK, "gui/static/passwords.txt"), "NAME"))
        check("an unresolved import refuses", refused({"scripts/run.py": "import no_such_dependency_xyz\n"}, None, "unresolved"))
        check("an include that matches nothing refuses",
              refused(None, _MANIFEST_OK.replace("gui/static/page.html", "gui/static/typo.html"), "matches nothing"))
        check("a script launched by name, neither packaged nor declared, refuses",
              refused({"scripts/run.py": "import os\nX = 'extra.py'\nY = 'lab_only.py'\n", "scripts/extra.py": ""}, None, "launches 'extra.py'"))
        check("a packaged .ps1 that names an unpackaged script refuses",
              refused({"scripts/tool.ps1": "python lab_only2.py\n", "scripts/lab_only2.py": ""}, None, "launches 'lab_only2.py'"))
        check("a comment in a .ps1 is not a reference",
              not refused({"scripts/tool.ps1": "# python lab_only2.py\nWrite-Output 1\n", "scripts/lab_only2.py": ""}))
        check("a short reason for an unpackaged file refuses the manifest",
              refused(None, _MANIFEST_OK.replace("the laboratory's own script, it stays on the lab machine and the window hides its button", "later"), "reason"))
        check("an unpackaged line that no packaged file names any more refuses (stale)",
              refused({"scripts/run.py": "import os\nfrom pkg import core\nHELPER = os.path.join('scripts', 'tool.ps1')\n"},
                      None, "named by no packaged file"))
        check("a manifest without format is refused",
              refused(None, _MANIFEST_OK.replace("format: 1\n", ""), "format"))
        # a cut import: left out with a reason, and the cut must still cut something
        lazy = {"pkg/core.py": "import json\nimport pip\ndef f():\n    import pkg.heavy\n", "pkg/heavy.py": "X = 1\n"}
        why = "the heavy module is optional here - the caller falls back to a table when it is missing"
        m_cut = _MANIFEST_OK + f"prune_imports:\n  pkg.heavy: {why}\n"
        root, mpath = _fresh(td, lazy, m_cut)
        pc = plan(root, mpath)
        check("a cut import keeps the module out of the package", "pkg/heavy.py" not in pc["members"]
              and pc["closure"]["pruned"] == {"pkg.heavy": ["pkg/core.py:4"]})
        root, mpath = _fresh(td, lazy)
        check("the same module is IN when nothing cuts it", "pkg/heavy.py" in plan(root, mpath)["members"])
        check("a cut that cuts nothing any more refuses (stale)",
              refused(None, _MANIFEST_OK + f"prune_imports:\n  pkg.nothing_imports_this: {why}\n", "cuts no import"))
        check("a cut without a real reason refuses",
              refused(lazy, _MANIFEST_OK + "prune_imports:\n  pkg.heavy: because\n", "reason"))
        # cards: login stripped, every bot off, the scan applies
        cards = os.path.join(td, "cards")
        _write(cards, {"live_family_a.json": json.dumps({"login": 123456, "symbol": "EURUSD", "magic": 7}),
                       "autostart.json": json.dumps({"bots": [{"name": "a", "config": "x", "enabled": True}]})})
        m_cards = _MANIFEST_OK + "cards:\n  glob: 'live_family_*.json'\n  strip_keys: [login]\n  autostart: autostart.json\n"
        root, mpath = _fresh(td, None, m_cards)
        rc = build(root, mpath, os.path.join(td, "outc"), cards_dir=cards, stamp=_STAMP)
        with zipfile.ZipFile(rc["zip"]) as zc:
            card = json.loads(zc.read("cards/live_family_a.json"))
            auto = json.loads(zc.read("cards/autostart.json"))
        check("the login number is stripped from a card", "login" not in card and card["symbol"] == "EURUSD")
        check("every bot is OFF in the packed autostart", all(b["enabled"] is False for b in auto["bots"]))
        check("the original card on disk is untouched",
              json.load(open(os.path.join(cards, "live_family_a.json")))["login"] == 123456)
        check("no cards folder means no cards, not an empty promise",
              refused(None, m_cards, "no file matches", cards_dir=os.path.join(td, "nowhere")))
        _write(cards, {"live_family_b.json": json.dumps({"login": 1, "broker": {"password": "x"}})})
        check("a card that carries a password refuses", refused(None, m_cards, "names a credential", cards_dir=cards))
        # direct scanner cases
        check("a .env file name is a credential", scan_secrets(".env", b"A=1"))
        check("plain data is clean", scan_secrets("data/x.json", b'{"symbol": "EURUSD", "magic": 1}') == [])
        check("a dotted key is judged by its own name", scan_secrets("a.json", b'{"max_tokens_per_day": 5}'))
        # module names for the probe
        try:
            module_names(["scripts/a.py", "gui/a.py"])
            check("two flat modules with one name are refused", False)
        except PackError:
            check("two flat modules with one name are refused", True)
        check("module names: package, submodule, flat script",
              module_names(["python_bridge/__init__.py", "python_bridge/live/driver.py", "scripts/x.py", "docs/y.md"]) ==
              [("python_bridge", "python_bridge/__init__.py"), ("python_bridge.live.driver", "python_bridge/live/driver.py"),
               ("x", "scripts/x.py")])
        # the probe: every module imports from the unpacked folder under -I, outside the tree
        root, mpath = _fresh(td)
        rp = build(root, mpath, os.path.join(td, "outp"), stamp=_STAMP)
        res = probe(rp["zip"])
        check("the probe imports every module from the unpacked copy", res.get("pkg.core") == "OK"
              and res.get("run") == "OK" and res.get("pkg") == "OK")
        m_ex = _MANIFEST_OK.replace("include:", "exclude:\n  - pkg/extra.py\ninclude:")
        root, mpath = _fresh(td, {"pkg/core.py": "import pkg.extra\n", "pkg/extra.py": "X = 1\n"}, m_ex)
        rx = build(root, mpath, os.path.join(td, "outx"), stamp=_STAMP)
        check("a module whose dependency was left out fails the probe",
              probe(rx["zip"]).get("pkg.core", "").startswith("FAIL ModuleNotFoundError"))
        try:
            probe(z)
            check("the probe refuses a package that does not verify", False)
        except PackError:
            check("the probe refuses a package that does not verify", True)
        if importlib.util.find_spec("MetaTrader5") is not None:
            root, mpath = _fresh(td, {"pkg/core.py": "import MetaTrader5 as mt5\nVALUE = 1\n"})
            ra = build(root, mpath, os.path.join(td, "outa"), stamp=_STAMP)
            check("the terminal package is stubbed: importing it is fine", probe(ra["zip"]).get("pkg.core") == "OK")
            root, mpath = _fresh(td, {"pkg/core.py": "import MetaTrader5 as mt5\nmt5.initialize()\n"})
            rb = build(root, mpath, os.path.join(td, "outb"), stamp=_STAMP)
            check("a module that talks to the terminal AT IMPORT fails the probe",
                  probe(rb["zip"]).get("pkg.core", "").startswith("FAIL RuntimeError"))
        else:
            print("  (MetaTrader5 is not installed here: the two stub checks were skipped)")
    if bad:
        print("SELF-TEST FAILED:")
        for b in bad:
            print("  -", b)
        return 1
    print(f"vps_pack self-test: OK ({n[0]} checks)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
