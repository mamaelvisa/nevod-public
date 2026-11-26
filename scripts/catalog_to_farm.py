#!/usr/bin/env python3
"""Closed campaigns of run_catalog -> the farm, verified, so that C: can be freed (T-597 / T-598, 17.10.2026; the operator's word in the chat).

WHY A TOOL: run_catalog is gitignored EVIDENCE (the cards behind the findings).  Its only other copy is the robocopy MIRROR of scripts/backup_to_nas.ps1
(/MIR = copy AND PURGE, every 4 hours) on the farm's /mnt/backup: delete a campaign locally and the next pass deletes it there too.  So the order is
fixed and enforced here:  plan -> copy (sha256 of every file on the way) -> verify on the farm -> shelter the NAS copies out of the mirror's reach ->
only then the OPERATOR frees the local folders.  This session never deletes the operator's data: `--free` is a dry run unless `--apply` is typed by him.

Stages (separate invocations):
  --plan             classify the folders; write logs/catalog_farm_plan.json; print the table and the totals
  --copy             stream the candidate folders to the farm (tar over ssh, IDLE priority), hash every file, write logs/catalog_farm_manifest.json
  --verify           on the farm: `sha256sum -c` of each copied folder and a file count; records verified / not
  --shelter          on the farm: move the NAS-mirror copies of the VERIFIED folders out of project/run_catalog into NevodBackup/run_catalog_archive
  --free [--apply]   local deletion of the folders that are verified AND sheltered AND unchanged since the copy; dry run without --apply
  --restore NAME     copy one folder back from the farm
  --self-test        fake farm in temp directories

A folder is a CANDIDATE when: not a symlink; task status done, or the task is absent from docs/tasks.yaml, or the folder carries no task id; newest file at
least --min-age-days (14) old; and its name is NOT mentioned in python_bridge/ or tests/ (live code and guards read it) nor in any running chain file
(logs/*cmds*.txt, logs/chains/*.json).  Open tasks stay local.  Folders named only by analysis scripts are candidates but flagged 'script' in the plan.
NEVER a candidate, never freed (checked again by --free): the folders the lab reads BY NAME through data, not code - every folder whose name starts with
T215_ (champion sources, control and plank cards) and every folder the champion registry run_catalog/T215_CHAMPIONS/champions.json names.  The first dry run
of 17.10 listed 20 of the 22 champion sources: python_bridge/t514 champion_card_config(sym) would have failed for every pair.
"""
import argparse
import hashlib
import io
import json
import os
import re
import shlex
import shutil
import stat
import subprocess
import sys
import tarfile
import time
import types

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CAT = os.path.join(ROOT, "run_catalog")
PLAN = os.path.join(ROOT, "logs", "catalog_farm_plan.json")
MAN = os.path.join(ROOT, "logs", "catalog_farm_manifest.json")
DEST = "/data2/run_catalog_archive"
NAS_ROOT = "/mnt/backup/backup/NevodBackup"
NAS_PROJECT = NAS_ROOT + "/project/run_catalog"
NAS_ARCHIVE = NAS_ROOT + "/run_catalog_archive"
MIN_AGE_DAYS = 14.0
VERIFY_MAX_AGE_H = 24 * 7
HOST_DEFAULT = "worker@192.0.2.40"
LIVE_PREFIXES = ("T215_",)          # the champion family: the lab reads these cards BY NAME (champion registry, plank registries, control cards): they never leave C: (found 17.10 19:30, the dry run had listed 20 of the 22 champion sources)
CHAMPION_REGISTRY = ("T215_CHAMPIONS", "champions.json")
LAB_DONORS = ("EURUSD_KOPILKA_2022_2026",)    # read BY NAME by a tool that runs for real: scripts/t130_live_tp.py DONOR_GLOB, the donor card of the live-family builder scripts/t138_live_family.py and its self-test (freed on 17.10, the self-test refused, the folder was restored from the farm copy 18.10 03:16)


def say(msg):
    print("%s %s" % (time.strftime("%H:%M:%S"), msg))
    sys.stdout.flush()


def idle_priority():
    try:
        import ctypes
        ctypes.windll.kernel32.SetPriorityClass(ctypes.windll.kernel32.GetCurrentProcess(), 0x40)      # IDLE_PRIORITY_CLASS
    except Exception:                                                                                  # not Windows: nothing to do
        pass


# ---------------------------------------------------------------- classification

def task_status(tasks_text):
    status = {}
    for m in re.finditer(r"\n  - id: (T-\d+)\n(.*?)(?=\n  - id: |\Z)", tasks_text.replace("\r\n", "\n"), re.S):
        st = re.search(r"^    status: (\S+)", m.group(2), re.M)
        status[m.group(1)] = st.group(1) if st else "?"
    return status


def walk_stats(path):
    """(bytes, files, newest mtime) of a folder; symlinks are not followed."""
    size, n, newest = 0, 0, 0.0
    stack = [path]
    while stack:
        p = stack.pop()
        try:
            with os.scandir(p) as it:
                for x in it:
                    try:
                        if x.is_dir(follow_symlinks=False):
                            stack.append(x.path)
                        else:
                            st = x.stat(follow_symlinks=False)
                            size += st.st_size
                            n += 1
                            newest = max(newest, st.st_mtime)
                    except OSError:
                        pass
        except OSError:
            pass
    return size, n, newest


def _read_tree(root, exts):
    parts = []
    for base, _dirs, files in os.walk(root):
        for f in files:
            if f.endswith(exts):
                try:
                    with io.open(os.path.join(base, f), encoding="utf-8", errors="replace") as fh:
                        parts.append(fh.read())
                except OSError:
                    pass
    return "\n".join(parts)


def reference_texts(root):
    """(hard, soft): text whose mention of a folder name PROTECTS it (live code, guards, running chains) / only flags it (analysis scripts)."""
    hard = [_read_tree(os.path.join(root, "python_bridge"), (".py",)), _read_tree(os.path.join(root, "tests"), (".py",))]
    logs = os.path.join(root, "logs")
    for f in os.listdir(logs) if os.path.isdir(logs) else []:
        if re.search(r"cmds.*\.txt$", f):
            hard.append(_read_tree_file(os.path.join(logs, f)))
    chains = os.path.join(logs, "chains")
    for f in os.listdir(chains) if os.path.isdir(chains) else []:
        if f.endswith(".json"):
            hard.append(_read_tree_file(os.path.join(chains, f)))
    return "\n".join(hard), _read_tree(os.path.join(root, "scripts"), (".py", ".sh", ".ps1"))


def _read_tree_file(path):
    try:
        with io.open(path, encoding="utf-8", errors="replace") as fh:
            return fh.read()
    except OSError:
        return ""


def effective_champion_catalogs(champions_mod=None):
    """Folders of EVERY effective champion, as the lab resolves them (scripts/champions.effective: the T215 list first, then the T187 list). The registry file read below is the T215 list only, and on
    18.10.2026 the operator's `--free --apply` took V9_USDCHF_CONS away from C: because USDCHF's champion lives in the T187 list: every tool that read that card failed with 'unknown run_id'
    until it was restored from the farm. Any failure to resolve protects nothing extra here, and the caller reports it."""
    try:
        if champions_mod is None:
            sys.path.insert(0, os.path.join(ROOT, "scripts"))
            import champions as champions_mod
        names = set()
        for e in champions_mod.all_effective():
            for k in ("catalog", "family"):
                if isinstance(e.get(k), str) and e.get(k):
                    names.add(e[k])
        return names
    except Exception:                                        # noqa: BLE001 - a resolver that fails must not stop the plan; the registry file still protects its own names
        return set()


def is_link(path):
    """A symlink OR a directory junction (Python 3.10 reports a junction as a plain directory): the data of such an entry lives elsewhere (18.10: AUDNZD_reference and EURUSD_reference point to D:), so there is nothing on C: to free."""
    try:
        st = os.lstat(path)
    except OSError:
        return False
    return stat.S_ISLNK(st.st_mode) or bool(getattr(st, "st_file_attributes", 0) & 0x400)


def registry_names(cat, extra=()):
    """Folder names that the champion registry points at (catalog, family and the run_catalog folder of every source): every history run reads the champion's card through it, so they stay local whatever their name."""
    names = set()
    try:
        with io.open(os.path.join(cat, *CHAMPION_REGISTRY), encoding="utf-8") as fh:
            reg = json.load(fh)
    except (OSError, ValueError):
        return names | set(extra)
    for e in reg if isinstance(reg, list) else []:
        for k in ("catalog", "family"):
            if isinstance(e.get(k), str):
                names.add(e[k])
        for t in e.get("top") or []:
            parts = str(t.get("source", "")).replace("\\", "/").split("/")
            if len(parts) >= 2 and parts[0] == "run_catalog":
                names.add(parts[1])
    return names | set(extra)


def is_protected(name, registry):
    """True for a folder the lab reads BY NAME: the champion family or anything the champion registry names."""
    return name.startswith(LIVE_PREFIXES) or name in registry or name in LAB_DONORS


def classify(name, status, age_days, hard_text, soft_text, min_age=MIN_AGE_DAYS, registry=frozenset()):
    """(is_candidate, reason, flag).  Reason names the rule that decided."""
    if is_protected(name, registry):
        return False, "read by name: the champion family (T215_) or the champion registry", ""
    m = re.match(r"T0*(\d+)", name)
    tid = "T-%s" % m.group(1) if m else None
    st = "no task id" if tid is None else status.get(tid, "absent")
    if st in ("open", "?", "blocked", "in_progress") or (st not in ("done", "absent", "no task id")):
        return False, "task %s is %s" % (tid, st), ""
    if age_days < min_age:
        return False, "touched %.1f days ago" % age_days, ""
    if name in hard_text:
        return False, "named in live code, tests or a running chain", ""
    return True, "task %s, untouched %.0f days" % (st, age_days), ("script" if name in soft_text else "")


def make_plan(root=ROOT, min_age=MIN_AGE_DAYS, now=None):
    now = now or time.time()
    cat = os.path.join(root, "run_catalog")
    status = task_status(_read_tree_file(os.path.join(root, "docs", "tasks.yaml")))
    hard, soft = reference_texts(root)
    registry = registry_names(cat, extra=effective_champion_catalogs() if os.path.abspath(cat) == os.path.abspath(CAT) else ())
    rows = []
    for e in sorted(os.scandir(cat), key=lambda x: x.name):
        if not e.is_dir(follow_symlinks=False) or is_link(e.path):
            continue
        size, n, newest = walk_stats(e.path)
        age = (now - newest) / 86400.0 if newest else 10 ** 6
        ok, why, flag = classify(e.name, status, age, hard, soft, min_age, registry)
        rows.append({"name": e.name, "bytes": size, "files": n, "age_days": round(age, 1), "candidate": ok, "why": why, "flag": flag})
    return rows


def show_plan(rows, out=say):
    cand = [r for r in rows if r["candidate"]]
    out("run_catalog: %d folders, %.1f GB; candidates %d folders, %.1f GB, %d files; kept local %d folders, %.1f GB" % (
        len(rows), sum(r["bytes"] for r in rows) / 1e9, len(cand), sum(r["bytes"] for r in cand) / 1e9, sum(r["files"] for r in cand),
        len(rows) - len(cand), sum(r["bytes"] for r in rows if not r["candidate"]) / 1e9))
    why = {}
    for r in rows:
        if not r["candidate"]:
            k = re.sub(r"[\d.]+ days ago", "N days ago", re.sub(r"T-\d+", "T-N", r["why"]))
            why.setdefault(k, [0, 0.0])
            why[k][0] += 1
            why[k][1] += r["bytes"]
    for k, (n, b) in sorted(why.items(), key=lambda kv: -kv[1][1]):
        out("  kept: %-52s %4d folders %7.1f GB" % (k, n, b / 1e9))
    for r in sorted(cand, key=lambda r: -r["bytes"])[:15]:
        out("  copy %6.2f GB %7d files age %5.1f d %-7s %s" % (r["bytes"] / 1e9, r["files"], r["age_days"], r["flag"], r["name"]))
    return cand


# ---------------------------------------------------------------- the farm behind one small interface

class SshFarm:
    """Every stage costs a FIXED number of ssh connections (a connection took 15-22 s on 17.10), never one per folder."""

    def __init__(self, host=HOST_DEFAULT):
        sys.path.insert(0, os.path.join(ROOT, "scripts"))
        import farm_check as FC
        self.host, self.opts = host, list(FC.SSH_OPTS)

    def _call(self, remote_cmd, data=None, timeout=3600):
        r = subprocess.run(["ssh", *self.opts, self.host, remote_cmd], input=data, capture_output=True, timeout=timeout)
        return r.returncode, (r.stdout + r.stderr).decode("utf-8", "replace")

    def run(self, script, timeout=3600):
        return self._call("bash -s", script.replace("\r\n", "\n").encode("utf-8"), timeout)

    def free_bytes(self, path):
        rc, out = self.run("df -B1 --output=avail %s | tail -n 1" % path)
        return int(out.strip().split()[-1]) if rc == 0 and out.strip() else 0

    def tar_sink(self, dest):
        return _SshSink(self.opts, self.host, dest)

    def write_text(self, path, text):
        rc, _out = self._call("mkdir -p %s && cat > %s" % (path.rsplit("/", 1)[0], path), text.encode("utf-8"), 900)
        return rc == 0

    def verify_many(self, dest, manifests):
        """{name: [(relative path, sha256), ...]} -> {name: (ok, file count on the farm, [bad lines])}: ONE upload and ONE remote script for all folders."""
        text = "".join("%s  %s\n" % (h, rel) for _n, files in sorted(manifests.items()) for rel, h in files)
        if not self.write_text(dest + "/.manifests/ALL.sha256", text):
            return dict((n, (False, -1, ["the manifest could not be uploaded"])) for n in manifests)
        names = " ".join(shlex.quote(n) for n in sorted(manifests))
        rc, out = self.run("cd %s && { sha256sum -c --quiet .manifests/ALL.sha256 2>&1; echo RC=${PIPESTATUS[0]}; }\n"
                           "for n in %s; do echo \"COUNT $n $(find \"$n\" -type f 2>/dev/null | wc -l)\"; done\n" % (dest, names))
        return parse_verify(out, manifests)

    def shelter_many(self, names):
        """{name: 'MOVED' | 'ARCHIVED' | 'ABSENT' | 'ERROR'}: ONE remote script.  ARCHIVED = no longer in project/run_catalog but already in the archive."""
        body = "".join('n=%s; if [ -d %s/"$n" ]; then mv -n %s/"$n" %s/"$n" && echo "MOVED $n" || echo "ERROR $n"; '
                       'elif [ -d %s/"$n" ]; then echo "ARCHIVED $n"; else echo "ABSENT $n"; fi\n' % (shlex.quote(n), NAS_PROJECT, NAS_PROJECT, NAS_ARCHIVE, NAS_ARCHIVE) for n in names)
        rc, out = self.run("mkdir -p %s\n%s" % (NAS_ARCHIVE, body))
        res = {}
        for ln in out.splitlines():
            word, _sp, name = ln.partition(" ")
            if word in ("MOVED", "ARCHIVED", "ABSENT", "ERROR") and name:
                res[name] = word
        return dict((n, res.get(n, "ERROR")) for n in names)

    def fetch_sink(self, src):
        return subprocess.Popen(["ssh", *self.opts, self.host, "tar -cf - -C %s ." % src], stdout=subprocess.PIPE)


def parse_verify(out, manifests):
    """Read the remote script's answer: sha256sum failure lines, RC=, COUNT <folder> <n>.  A folder is OK only with no failure line of its own, the right file count,
    and a remote script that really ran (an RC line); a non-zero RC with no file line at all fails EVERY folder (the checker itself broke)."""
    counts, bad, rc = {}, {}, None
    for ln in out.splitlines():
        if ln.startswith("COUNT "):
            parts = ln.split(" ")
            try:
                counts[" ".join(parts[1:-1])] = int(parts[-1])
            except ValueError:
                pass
        elif ln.startswith("RC="):
            rc = ln.strip()
        else:
            m = re.match(r"^(?:sha256sum: )?(.+?): (?:FAILED.*|No such file or directory)$", ln.strip())
            if m:
                bad.setdefault(m.group(1).split("/", 1)[0], []).append(ln.strip())
    broken = rc is None or (rc != "RC=0" and not bad)
    return dict((n, (not broken and n not in bad and counts.get(n, -1) == len(files), counts.get(n, -1), bad.get(n, ["the checker did not run cleanly"] if broken else [])))
                for n, files in manifests.items())


class _SshSink:
    """tarfile writes records of 10 KB; a Windows pipe write per record cost a context switch each (7 MB/s measured 17.10, the pipe itself takes 90 MB/s),
    so the records are collected and handed to ssh in blocks of BLOCK bytes."""
    BLOCK = 4 << 20

    def __init__(self, opts, host, dest):
        self.p = subprocess.Popen(["ssh", *opts, host, "mkdir -p %s && tar -xf - -C %s" % (dest, dest)], stdin=subprocess.PIPE)
        self.buf = bytearray()

    def write(self, b):
        self.buf += b
        if len(self.buf) >= self.BLOCK:
            self._flush()
        return len(b)

    def _flush(self):
        if self.buf:
            self.p.stdin.write(bytes(self.buf))
            self.buf = bytearray()

    def close(self):
        self._flush()
        self.p.stdin.close()
        return self.p.wait()


class LocalFarm:
    """A fake farm: directories under `base` stand for the farm's paths (self-test only)."""

    def __init__(self, base, free=10 ** 12):
        self.base, self._free = base, free
        self.corrupt = set()                       # relative paths damaged right after the copy
        self.stream_rc = 0                         # the exit code the receiving tar reports at the end of a stream

    def p(self, path):
        return os.path.join(self.base, path.lstrip("/"))

    def free_bytes(self, path):
        return self._free

    def tar_sink(self, dest):
        return _MemSink(self.p(dest), self.corrupt, self)

    def fetch_sink(self, src):
        buf = io.BytesIO()
        with tarfile.open(fileobj=buf, mode="w") as tf:
            tf.add(self.p(src), arcname=".")
        buf.seek(0)
        return types.SimpleNamespace(stdout=buf, wait=lambda: 0)

    def write_text(self, path, text):
        os.makedirs(os.path.dirname(self.p(path)), exist_ok=True)
        with io.open(self.p(path), "w", encoding="utf-8", newline="\n") as fh:
            fh.write(text)
        return True

    def verify_many(self, dest, manifests):
        res = {}
        for name, files in manifests.items():
            bad = []
            for rel, h in files:
                fp = os.path.join(self.p(dest), rel)
                if not os.path.exists(fp) or hashlib.sha256(open(fp, "rb").read()).hexdigest() != h:
                    bad.append(rel + ": FAILED")
            count = sum(len(f) for _b, _d, f in os.walk(os.path.join(self.p(dest), name)))
            res[name] = (not bad and count == len(files), count, bad)
        return res

    def shelter_many(self, names):
        res = {}
        for folder in names:
            src = self.p(NAS_PROJECT + "/" + folder)
            if os.path.isdir(src):
                os.makedirs(self.p(NAS_ARCHIVE), exist_ok=True)
                os.rename(src, self.p(NAS_ARCHIVE + "/" + folder))
                res[folder] = "MOVED"
            else:
                res[folder] = "ARCHIVED" if os.path.isdir(self.p(NAS_ARCHIVE + "/" + folder)) else "ABSENT"
        return res


class _MemSink:
    def __init__(self, dest, corrupt, farm=None):
        self.dest, self.buf, self.corrupt, self.farm = dest, io.BytesIO(), corrupt, farm

    def write(self, b):
        return self.buf.write(b)

    def close(self):
        os.makedirs(self.dest, exist_ok=True)
        self.buf.seek(0)
        with tarfile.open(fileobj=self.buf, mode="r:") as tf:
            tf.extractall(self.dest)
        for rel in self.corrupt:
            fp = os.path.join(self.dest, rel)
            if os.path.exists(fp):
                with open(fp, "ab") as fh:
                    fh.write(b"X")
        return self.farm.stream_rc if self.farm is not None else 0


# ---------------------------------------------------------------- copy / verify / shelter / free

class _Hashing:
    def __init__(self, f):
        self.f, self.h, self.n = f, hashlib.sha256(), 0

    def read(self, size=-1):
        b = self.f.read(size)
        self.h.update(b)
        self.n += len(b)
        return b


def load_manifest(path=MAN):
    try:
        with io.open(path, encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return {"folders": {}}


def save_manifest(man, path=MAN):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with io.open(tmp, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(man, fh, ensure_ascii=False, indent=1)
    os.replace(tmp, path)


def add_folder(tf, cat, name, opener=open):
    """Add one folder to an OPEN tar stream; returns the manifest entry.  'copied' here means 'read and written to the stream without an error':
    only the verification on the farm says that the bytes arrived.  A file that changes while it is read marks the folder 'changed'."""
    base = os.path.join(cat, name)
    files, changed, errors = [], False, []
    for b, dirs, fnames in os.walk(base):
        dirs.sort()
        for fn in sorted(fnames):
            fp = os.path.join(b, fn)
            rel = os.path.relpath(fp, cat).replace(os.sep, "/")
            if os.path.islink(fp):
                continue
            try:
                with opener(fp, "rb") as fh:
                    st0 = os.fstat(fh.fileno())
                    ti = tarfile.TarInfo(rel)
                    ti.size, ti.mtime, ti.mode = st0.st_size, st0.st_mtime, 0o644
                    hr = _Hashing(fh)
                    tf.addfile(ti, hr)
                    st1 = os.fstat(fh.fileno())
                if st1.st_size != st0.st_size or st1.st_mtime != st0.st_mtime:
                    changed = True
                files.append([rel, st0.st_size, hr.h.hexdigest(), st0.st_mtime])
            except BrokenPipeError:
                raise                                   # the connection is gone: stop the whole stream, do not fail file after file
            except (OSError, tarfile.TarError) as exc:
                errors.append("%s: %s" % (rel, exc))
    return {"copied": not errors, "changed": changed, "errors": errors[:5], "files": files, "bytes": sum(f[1] for f in files), "copied_at": time.strftime("%Y-%m-%d %H:%M:%S")}


def copy_folder(farm, cat, name, dest=DEST, opener=open):
    """One folder through its own stream (a one-off; run_copy streams a whole batch through ONE connection)."""
    sink = farm.tar_sink(dest)
    tf = tarfile.open(fileobj=sink, mode="w|", format=tarfile.PAX_FORMAT)
    try:
        ent = add_folder(tf, cat, name, opener)
    finally:
        tf.close()
        rc = sink.close()
    ent["copied"] = ent["copied"] and rc == 0
    return ent


def run_copy(farm, rows, cat=CAT, man_path=MAN, dest=DEST, out=say, limit_gb=None, opener=open):
    """ONE ssh + ONE tar for the whole batch (a connection per folder cost 15-22 s each, 17.10).  Folders already VERIFIED on the farm are skipped; the others are
    (re)copied, so a stream that broke half-way is repeated by the next call."""
    cand = [r for r in rows if r["candidate"]]
    need = sum(r["bytes"] for r in cand)
    free = farm.free_bytes(dest.rsplit("/", 1)[0])
    if free < need * 1.3:
        raise SystemExit("the farm volume has %.1f GB free for %.1f GB of folders (needs 1.3x)" % (free / 1e9, need / 1e9))
    man = load_manifest(man_path)
    todo = [r for r in cand if not man["folders"].get(r["name"], {}).get("verified")]
    if not todo:
        return man
    sink = farm.tar_sink(dest)
    tf = tarfile.open(fileobj=sink, mode="w|", format=tarfile.PAX_FORMAT)
    added, done = [], 0.0
    try:
        for r in todo:
            if limit_gb is not None and done >= limit_gb * 1e9:
                out("limit of %.1f GB reached; the next call continues" % limit_gb)
                break
            t0 = time.time()
            ent = add_folder(tf, cat, r["name"], opener)
            man["folders"][r["name"]] = ent
            added.append(r["name"])
            save_manifest(man, man_path)
            done += ent["bytes"]
            out("streamed %-40s %6.2f GB %6d files %s%s  (%.0f s)" % (r["name"], ent["bytes"] / 1e9, len(ent["files"]), "OK" if ent["copied"] else "ERRORS",
                                                                    " CHANGED-WHILE-READ" if ent["changed"] else "", time.time() - t0))
    finally:
        tf.close()
        rc = sink.close()
    for name in added:
        man["folders"][name]["stream_rc"] = rc
        if rc != 0:
            man["folders"][name]["copied"] = False
    save_manifest(man, man_path)
    if rc != 0:
        out("the receiving tar ended with rc=%s: the folders of this call are marked not copied" % rc)
    return man


def run_verify(farm, man_path=MAN, dest=DEST, out=say):
    man = load_manifest(man_path)
    todo = {}
    for name, ent in sorted(man["folders"].items()):
        if not ent.get("copied") or ent.get("changed"):
            ent["verified"] = False
        else:
            todo[name] = [(f[0], f[2]) for f in ent["files"]]
    res = farm.verify_many(dest, todo) if todo else {}
    now = time.strftime("%Y-%m-%d %H:%M:%S")
    for name in sorted(todo):
        ok, count, bad = res.get(name, (False, -1, ["no answer"]))
        ent = man["folders"][name]
        ent["verified"] = bool(ok)
        ent["verified_at"] = now
        if not ok:
            out("verify %-40s FAILED (%d files on the farm, %d in the manifest) %s" % (name, count, len(todo[name]), str(bad[:3])))
    out("verify: %d folders checked on the farm, %d OK, %d failed" % (len(todo), sum(1 for n in todo if man["folders"][n]["verified"]), sum(1 for n in todo if not man["folders"][n]["verified"])))
    save_manifest(man, man_path)
    return man


def run_shelter(farm, man_path=MAN, out=say):
    man = load_manifest(man_path)
    todo = [n for n, e in sorted(man["folders"].items()) if e.get("verified") and not e.get("sheltered")]
    res = farm.shelter_many(todo) if todo else {}
    for n in todo:
        r = res.get(n, "ERROR")
        man["folders"][n]["nas"] = r
        man["folders"][n]["sheltered"] = r in ("MOVED", "ARCHIVED")
    out("shelter: %d verified folders: %d moved or already in the archive, %d without a mirror copy or failed" % (
        len(todo), sum(1 for n in todo if man["folders"][n]["sheltered"]), sum(1 for n in todo if not man["folders"][n]["sheltered"])))
    save_manifest(man, man_path)
    return man


def unchanged_locally(cat, name, ent, interrupted=False):
    """True when the local folder is exactly what was copied.  After an INTERRUPTED free run (the folder is named in the
    sidecar written before the first file goes) a file that is gone is not a change - the verified farm copy has it -
    but a file that is still here must match the manifest, and a file that is not in the manifest still blocks."""
    present = 0
    for rel, size, _h, mtime in ent["files"]:
        fp = os.path.join(cat, *rel.split("/"))
        try:
            st = os.stat(fp)
        except OSError:
            if interrupted:
                continue
            return False
        present += 1
        if st.st_size != size or abs(st.st_mtime - mtime) > 2.0:
            return False
    files_now = sum(len(f) for _b, _d, f in os.walk(os.path.join(cat, name)))
    return files_now == (present if interrupted else len(ent["files"]))


FREE_RETRIES = 3
FREE_WAIT_S = 5.0


def _freeing_path(man_path):
    return man_path + ".freeing"


def load_freeing(man_path):
    """{folder: when a free run started deleting it}: a small sidecar, so that marking costs no rewrite of the manifest."""
    try:
        with io.open(_freeing_path(man_path), encoding="utf-8") as fh:
            d = json.load(fh)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _save_freeing(man_path, d):
    tmp = _freeing_path(man_path) + ".tmp"
    with io.open(tmp, "w", encoding="utf-8") as fh:
        json.dump(d, fh, sort_keys=True)
    os.replace(tmp, _freeing_path(man_path))


def _chmod_retry(func, path, _exc):
    os.chmod(path, 0o700)
    func(path)


def run_free(cat=CAT, man_path=MAN, apply=False, now=None, out=say, require_shelter=True, retries=None, wait_s=None):
    retries = FREE_RETRIES if retries is None else retries
    wait_s = FREE_WAIT_S if wait_s is None else wait_s
    man = load_manifest(man_path)
    now = now or time.time()
    registry = registry_names(cat, extra=effective_champion_catalogs() if os.path.abspath(cat) == os.path.abspath(CAT) else ())
    freeing = load_freeing(man_path)
    todo, skipped = [], []
    for name, ent in sorted(man["folders"].items()):
        why = None
        if is_protected(name, registry):
            why = "protected: read by name (champion family / registry)"
        elif not ent.get("verified"):
            why = "not verified on the farm"
        elif require_shelter and not ent.get("sheltered"):
            why = "NAS copy not sheltered (the mirror would purge it)"
        elif is_link(os.path.join(cat, name)):
            why = "a link: the data lives elsewhere, nothing on C: to free"
        elif not os.path.isdir(os.path.join(cat, name)):
            why = "already gone locally"
        else:
            vt = time.mktime(time.strptime(ent.get("verified_at", "1970-01-01 00:00:00"), "%Y-%m-%d %H:%M:%S"))
            if now - vt > VERIFY_MAX_AGE_H * 3600:
                why = "verification older than %d h" % VERIFY_MAX_AGE_H
            elif not unchanged_locally(cat, name, ent, interrupted=name in freeing):
                why = "changed locally since the copy"
        (skipped if why else todo).append((name, ent, why))
    total = sum(e["bytes"] for _n, e, _w in todo)
    out("%s: %d folders, %.1f GB logical would be removed from %s; %d skipped" % ("APPLY" if apply else "DRY RUN", len(todo), total / 1e9, cat, len(skipped)))
    for n, e, w in skipped:
        if w != "already gone locally" and not w.startswith("protected") and not w.startswith("a link"):
            out("  skipped %-40s %s" % (n, w))
    prot = [n for n, _e, w in skipped if w.startswith("protected")]
    if prot:
        out("  kept on C: %d folders the lab reads by name (the T215_ champion family and the champion registry), e.g. %s" % (len(prot), ", ".join(prot[:3])))
    if not apply:
        out("nothing was deleted; to delete: --free --apply (the operator's hand)")
        return todo, skipped
    failed = []
    for name, ent, _w in todo:
        target = os.path.join(cat, name)
        freeing[name] = time.strftime("%Y-%m-%d %H:%M:%S")          # on disk BEFORE the first file goes: a crash leaves a trace the next run understands
        _save_freeing(man_path, freeing)
        err = None
        for attempt in range(1, retries + 1):
            try:
                shutil.rmtree(target, onerror=_chmod_retry)
                err = None
                break
            except OSError as e:
                err = e
                out("  %s: %s (attempt %d of %d)" % (name, str(e)[:160], attempt, retries))
                if attempt < retries:
                    time.sleep(wait_s)
        if err is not None:
            failed.append(name)
            out("LOCKED, left on C: %s (a file is in use); run --free --apply again when it is free" % name)
            continue
        ent["freed_at"] = time.strftime("%Y-%m-%d %H:%M:%S")
        save_manifest(man, man_path)
        freeing.pop(name, None)
        _save_freeing(man_path, freeing)
        out("removed %s" % name)
    if failed:
        out("%d of %d folders left because a file was in use: %s" % (len(failed), len(todo), ", ".join(failed)))
    return todo, skipped


def run_restore(farm, name, cat=CAT, dest=DEST, out=say, man_path=MAN):
    target = os.path.join(cat, name)
    if os.path.exists(target):
        raise SystemExit("%s already exists locally" % target)
    os.makedirs(target)
    p = farm.fetch_sink(dest + "/" + name)
    with tarfile.open(fileobj=p.stdout, mode="r|") as tf:
        tf.extractall(target)
    p.wait()
    # 18.10.2026: what came back is judged against the manifest's sha256 list (the farm copy was verified against it), and the entry stops being 'freed' - otherwise the next `--free --apply`
    # would take the restored folder away again
    man = load_manifest(man_path)
    ent = man["folders"].get(name)
    if ent:
        bad = []
        for rel, size, sha, _mt in ent.get("files", []):
            fp = os.path.join(cat, *rel.split("/"))
            if not os.path.isfile(fp) or os.path.getsize(fp) != size or hashlib.sha256(open(fp, "rb").read()).hexdigest() != sha:
                bad.append(rel)
        if bad:
            raise SystemExit("RESTORE MISMATCH %s: %d of %d files differ from the manifest, e.g. %s" % (name, len(bad), len(ent.get("files", [])), bad[0]))
        ent.pop("freed_at", None)
        ent["restored_at"] = time.strftime("%Y-%m-%d %H:%M:%S")
        save_manifest(man, man_path)
        out("restored %s (%d files verified against the manifest; no longer marked freed)" % (name, len(ent.get("files", []))))
    else:
        out("restored %s (no manifest entry: not verified)" % name)


# ---------------------------------------------------------------- command line

def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    g = ap.add_mutually_exclusive_group(required=True)
    for opt in ("--plan", "--copy", "--verify", "--shelter", "--free", "--self-test"):
        g.add_argument(opt, action="store_true")
    g.add_argument("--restore", metavar="NAME")
    ap.add_argument("--apply", action="store_true", help="--free: really delete (the operator's hand)")
    ap.add_argument("--min-age-days", type=float, default=MIN_AGE_DAYS)
    ap.add_argument("--host", default=HOST_DEFAULT)
    ap.add_argument("--limit-gb", type=float, default=None, help="--copy: stop after about this much and continue on the next call")
    opts = ap.parse_args(argv)
    if opts.self_test:
        return self_test()
    if opts.plan:
        rows = make_plan(min_age=opts.min_age_days)
        os.makedirs(os.path.dirname(PLAN), exist_ok=True)
        with io.open(PLAN, "w", encoding="utf-8", newline="\n") as fh:
            json.dump(rows, fh, ensure_ascii=False, indent=1)
        show_plan(rows)
        return 0
    if opts.free:
        run_free(apply=opts.apply)
        return 0
    farm = SshFarm(opts.host)
    if opts.copy:
        idle_priority()
        with io.open(PLAN, encoding="utf-8") as fh:
            run_copy(farm, json.load(fh), limit_gb=opts.limit_gb)
    elif opts.verify:
        run_verify(farm)
    elif opts.shelter:
        run_shelter(farm)
    elif opts.restore:
        run_restore(farm, opts.restore)
    return 0


# ---------------------------------------------------------------- self-test

def _mk(root, name, files, age_days, now):
    d = os.path.join(root, "run_catalog", name)
    for rel, data in files.items():
        fp = os.path.join(d, *rel.split("/"))
        os.makedirs(os.path.dirname(fp), exist_ok=True)
        with open(fp, "wb") as fh:
            fh.write(data)
        os.utime(fp, (now - age_days * 86400, now - age_days * 86400))


def self_test():
    import tempfile
    bad = []

    def check(cond, msg):
        if not cond:
            bad.append(msg)

    def raises(exc, fn, msg):
        try:
            fn()
        except exc:
            return
        except Exception as e:
            bad.append("%s (raised %s: %s)" % (msg, type(e).__name__, e))
            return
        bad.append(msg)

    quiet = lambda m: None
    now = 1_800_000_000.0
    with tempfile.TemporaryDirectory() as td:
        root = os.path.join(td, "repo")
        os.makedirs(os.path.join(root, "docs"))
        os.makedirs(os.path.join(root, "python_bridge"))
        os.makedirs(os.path.join(root, "tests"))
        os.makedirs(os.path.join(root, "scripts"))
        os.makedirs(os.path.join(root, "logs", "chains"))
        with open(os.path.join(root, "docs", "tasks.yaml"), "w", encoding="utf-8") as fh:
            fh.write("\n  - id: T-100\n    status: done\n\n  - id: T-200\n    status: open\n\n  - id: T-300\n    status: done\n")
        with open(os.path.join(root, "python_bridge", "live.py"), "w", encoding="utf-8") as fh:
            fh.write("POOL = 'T300_LIVE_POOL'\n")
        with open(os.path.join(root, "scripts", "old.py"), "w", encoding="utf-8") as fh:
            fh.write("DATA = 'run_catalog/T100_DONE_OLD'\n")
        with open(os.path.join(root, "logs", "T9_cmds.txt"), "w", encoding="utf-8") as fh:
            fh.write("python x.py --pool T777_CHAIN_POOL\n")
        _mk(root, "T100_DONE_OLD", {"a.json": b"alpha" * 100, "sub/b.json.gz": b"beta" * 50}, 30, now)
        _mk(root, "T100_DONE_FRESH", {"a.json": b"fresh"}, 2, now)
        _mk(root, "T200_OPEN_OLD", {"a.json": b"open"}, 40, now)
        _mk(root, "T300_LIVE_POOL", {"a.json": b"live"}, 40, now)
        _mk(root, "T777_CHAIN_POOL", {"a.json": b"chain"}, 40, now)
        _mk(root, "T999_ABSENT_OLD", {"a.json": b"absent task", "c/d/e.json": b"deep"}, 20, now)
        _mk(root, "T101_DONE_INTACT", {"a.json": b"intact" * 10}, 25, now)
        _mk(root, "TAPE_NOID_OLD", {"a.json": b"no id"}, 70, now)
        reg_doc = [{"catalog": "T401_REGISTRY_CAT", "family": "T402_REGISTRY_FAM", "symbol": "XXX",
                    "top": [{"rank": 1, "source": "run_catalog\\T400_REGISTRY_SRC\\x.json"}, {"rank": 2, "source": "run_catalog/T400_REGISTRY_SRC2/y.json"},
                            {"rank": 3, "source": "elsewhere/T403_NOT_RUN_CATALOG/z.json"}, {"rank": 4}]},
                   {"symbol": "YYY", "catalog": 7}]
        _mk(root, "T215_CHAMPIONS", {"champions.json": json.dumps(reg_doc).encode("utf-8")}, 40, now)
        for nm_ in ("T215_PASSPORT_FAKE", "T400_REGISTRY_SRC", "T400_REGISTRY_SRC2", "T401_REGISTRY_CAT", "T402_REGISTRY_FAM"):
            _mk(root, nm_, {"a.json": b"read by name"}, 40, now)
        rows = make_plan(root, now=now)
        by = {r["name"]: r for r in rows}
        check(by["T100_DONE_OLD"]["candidate"] and by["T100_DONE_OLD"]["flag"] == "script", "a done, old folder named only by an analysis script is a candidate, flagged")
        check(by["T999_ABSENT_OLD"]["candidate"] and by["TAPE_NOID_OLD"]["candidate"], "a task absent from the registry and a folder without a task id are candidates when old")
        check(not by["T100_DONE_FRESH"]["candidate"] and "days ago" in by["T100_DONE_FRESH"]["why"], "a folder touched 2 days ago stays")
        check(not by["T200_OPEN_OLD"]["candidate"] and "open" in by["T200_OPEN_OLD"]["why"], "a folder of an open task stays")
        check(not by["T300_LIVE_POOL"]["candidate"] and "live code" in by["T300_LIVE_POOL"]["why"], "a folder named in python_bridge stays")
        check(not by["T777_CHAIN_POOL"]["candidate"] and "running chain" in by["T777_CHAIN_POOL"]["why"], "a folder named in a running chain's command file stays")
        check(by["T100_DONE_OLD"]["bytes"] == 500 + 200 and by["T100_DONE_OLD"]["files"] == 2, "sizes and file counts are those of the folder")
        check(not classify("T100_X", {"T-100": "done"}, 13.9, "", "")[0] and classify("T100_X", {"T-100": "done"}, 14.0, "", "")[0], "the age limit is 14 days, inclusive")
        check(not classify("T100_X", {"T-100": "done"}, 40, "xT100_Xy", "")[0], "a name that occurs inside live text protects the folder")
        cat0 = os.path.join(root, "run_catalog")
        rn = registry_names(cat0)
        check(rn == {"T401_REGISTRY_CAT", "T402_REGISTRY_FAM", "T400_REGISTRY_SRC", "T400_REGISTRY_SRC2"},
              "the registry names catalog, family and the run_catalog folder of every source (either slash), nothing outside run_catalog, no crash on a malformed entry: %s" % sorted(rn))
        check(registry_names(os.path.join(td, "nowhere")) == set(), "a missing registry names nothing")
        os.makedirs(os.path.join(td, "badreg", "T215_CHAMPIONS"))
        with open(os.path.join(td, "badreg", "T215_CHAMPIONS", "champions.json"), "w", encoding="utf-8") as fh:
            fh.write("{not json")
        check(registry_names(os.path.join(td, "badreg")) == set(), "a registry that does not parse names nothing and does not crash")
        for nm_ in ("T215_PASSPORT_FAKE", "T215_CHAMPIONS"):
            check(not by[nm_]["candidate"] and "champion" in by[nm_]["why"], "%s: the T215_ family is never a candidate, however old and whatever its task: %s" % (nm_, by[nm_]["why"]))
        for nm_ in ("T400_REGISTRY_SRC", "T400_REGISTRY_SRC2", "T401_REGISTRY_CAT", "T402_REGISTRY_FAM"):
            check(not by[nm_]["candidate"] and "champion" in by[nm_]["why"], "%s: a folder the champion registry names stays: %s" % (nm_, by[nm_]["why"]))
        check(classify("T403_NOT_RUN_CATALOG", {}, 40, "", "", registry=rn)[0], "a source outside run_catalog protects no folder of that name")
        check(is_protected("T215_X", set()) and not is_protected("T2150_X", set()) and not is_protected("T21_X", set()) and is_protected("Z", {"Z"}) and not is_protected("Z", set()),
              "the prefix is T215_ with the underscore (T2150_X is another task); the registry is a set of whole names")

        # copy -> verify -> shelter -> free, on a fake farm
        farm = LocalFarm(os.path.join(td, "farm"))
        cat = os.path.join(root, "run_catalog")
        man_path = os.path.join(td, "manifest.json")
        os.makedirs(farm.p(NAS_PROJECT + "/T100_DONE_OLD"))
        with open(farm.p(NAS_PROJECT + "/T100_DONE_OLD/a.json"), "wb") as fh:
            fh.write(b"mirror copy")
        os.makedirs(farm.p(NAS_PROJECT + "/T999_ABSENT_OLD"))
        os.makedirs(farm.p(NAS_PROJECT + "/T101_DONE_INTACT"))
        opened = []
        real_sink = farm.tar_sink
        farm.tar_sink = lambda dest: (opened.append(dest) or real_sink(dest))
        man = run_copy(farm, rows, cat, man_path, DEST, quiet)
        farm.tar_sink = real_sink
        check(len(opened) == 1, "a whole batch goes through ONE stream, not one connection per folder: %d" % len(opened))
        names = sorted(man["folders"])
        check(names == ["T100_DONE_OLD", "T101_DONE_INTACT", "T999_ABSENT_OLD", "TAPE_NOID_OLD"], "only the candidates are copied: %s" % names)
        e = man["folders"]["T100_DONE_OLD"]
        check(e["copied"] and not e["changed"] and len(e["files"]) == 2 and e["bytes"] == 700, "the manifest has both files and their bytes")
        check(sorted(f[0] for f in e["files"]) == ["T100_DONE_OLD/a.json", "T100_DONE_OLD/sub/b.json.gz"], "manifest paths are relative to run_catalog with forward slashes")
        check(e["files"][0][2] == hashlib.sha256(b"alpha" * 100).hexdigest(), "the sha256 is that of the file content")
        check(os.path.isfile(os.path.join(farm.p(DEST), "T100_DONE_OLD", "sub", "b.json.gz")), "the tree arrives on the farm")
        man = run_verify(farm, man_path, DEST, quiet)
        check(all(x["verified"] for x in man["folders"].values()), "a faithful copy verifies")
        # a receiving tar that fails marks every folder of the call as not copied
        farm7 = LocalFarm(os.path.join(td, "farm7"))
        farm7.stream_rc = 2
        man7 = run_copy(farm7, rows, cat, os.path.join(td, "m7.json"), DEST, quiet)
        check(man7["folders"] and not any(e["copied"] for e in man7["folders"].values()) and all(e["stream_rc"] == 2 for e in man7["folders"].values()), "a failed receiving tar marks the folders not copied")
        # a second call skips what is verified and re-streams what is not
        run_verify(farm, man_path, DEST, quiet)
        opened2 = []
        farm.tar_sink = lambda dest: (opened2.append(dest) or real_sink(dest))
        run_copy(farm, rows, cat, man_path, DEST, quiet)
        check(not opened2, "folders that are all verified need no stream at all")
        mx = load_manifest(man_path)
        mx["folders"]["T999_ABSENT_OLD"]["verified"] = False
        save_manifest(mx, man_path)
        seen_names = []
        farm.tar_sink = lambda dest: (opened2.append(dest) or real_sink(dest))
        mx2 = run_copy(farm, rows, cat, man_path, DEST, lambda m: seen_names.append(m))
        farm.tar_sink = real_sink
        check(len(opened2) == 1 and len(seen_names) == 1 and "T999_ABSENT_OLD" in seen_names[0], "only the unverified folder is streamed again: %s" % seen_names)
        run_verify(farm, man_path, DEST, quiet)
        # a damaged copy must not verify
        farm2 = LocalFarm(os.path.join(td, "farm2"))
        farm2.corrupt = {"T999_ABSENT_OLD/a.json"}
        man2_path = os.path.join(td, "manifest2.json")
        run_copy(farm2, rows, cat, man2_path, DEST, quiet)
        m2 = run_verify(farm2, man2_path, DEST, quiet)
        check(not m2["folders"]["T999_ABSENT_OLD"]["verified"] and m2["folders"]["T100_DONE_OLD"]["verified"], "a copy damaged after the transfer fails verification, the others pass")
        # the ssh sink hands the stream over in big blocks, in order, and flushes the rest at close
        class FakeStdin:
            def __init__(self):
                self.writes = []

            def write(self, b):
                self.writes.append(bytes(b))

            def close(self):
                self.closed = True

        class FakePopen:
            def __init__(self, *a, **k):
                self.stdin = FakeStdin()

            def wait(self):
                return 0
        import subprocess as _sp
        real_popen = _sp.Popen
        _sp.Popen = FakePopen
        try:
            snk = _SshSink(["-o", "x"], "worker@host", DEST)
        finally:
            _sp.Popen = real_popen
        payload = [bytes([i % 251]) * 10240 for i in range(1000)]
        for chunk in payload:
            snk.write(chunk)
        rc_ = snk.close()
        got = b"".join(snk.p.stdin.writes)
        check(got == b"".join(payload) and rc_ == 0 and getattr(snk.p.stdin, "closed", False), "the ssh sink keeps every byte, in order, and closes the pipe")
        check(len(snk.p.stdin.writes) <= 4, "10,240,000 bytes in 1000 records reach the pipe in a few blocks, not one write per record: %d writes" % len(snk.p.stdin.writes))
        # the answer of the remote script is read strictly
        mf = {"A": [("A/x", "h1"), ("A/y", "h2")], "B": [("B/z", "h3")]}
        good = "RC=0\nCOUNT A 2\nCOUNT B 1\n"
        check(parse_verify(good, mf) == {"A": (True, 2, []), "B": (True, 1, [])}, "a clean answer verifies every folder")
        check(not parse_verify("RC=1\nA/x: FAILED\nCOUNT A 2\nCOUNT B 1\n", mf)["A"][0] and parse_verify("RC=1\nA/x: FAILED\nCOUNT A 2\nCOUNT B 1\n", mf)["B"][0], "a failure line fails its own folder only")
        check(not parse_verify("RC=1\nsha256sum: B/z: No such file or directory\nCOUNT A 2\nCOUNT B 0\n", mf)["B"][0], "a missing file fails its folder")
        check(not any(v[0] for v in parse_verify("RC=1\nCOUNT A 2\nCOUNT B 1\n", mf).values()), "a non-zero RC with no file line fails EVERY folder")
        check(not any(v[0] for v in parse_verify("COUNT A 2\nCOUNT B 1\n", mf).values()), "an answer without an RC line verifies nothing")
        check(not any(v[0] for v in parse_verify("A/x: FAILED\nCOUNT A 2\nCOUNT B 1\n", mf).values()), "an answer without an RC line verifies nothing even when one failure line is there")
        check(not parse_verify("RC=0\nCOUNT A 3\nCOUNT B 1\n", mf)["A"][0], "a wrong file count fails the folder")
        check(not parse_verify("RC=0\nCOUNT A 2\n", mf)["B"][0], "a folder without a COUNT line is not verified")
        check(parse_verify("RC=0\nCOUNT a b 1\n", {"a b": [("a b/z", "h")]})["a b"][0], "folder names with a space are read whole")
        # the ssh farm: a fixed number of connections per stage, the manifest directory is created, every folder is named
        import subprocess as sp
        calls = []
        real_run = sp.run

        def fake_run(cmd, input=None, capture_output=True, timeout=None):
            calls.append((cmd[-1], (input or b"").decode("utf-8", "replace")))
            body = input.decode("utf-8", "replace") if input else ""
            out_ = "RC=0\nCOUNT A 2\nCOUNT B 1\n" if "sha256sum -c" in body else ("MOVED A\nABSENT B\n" if "mv -n" in body else "")
            return sp.CompletedProcess(cmd, 0, out_.encode(), b"")
        sp.run = fake_run
        try:
            sf = SshFarm("worker@host")
            r1 = sf.verify_many(DEST, mf)
            c1 = list(calls)
            calls.clear()
            r2 = sf.shelter_many(["A", "B", "C"])
            c2 = list(calls)
        finally:
            sp.run = real_run
        check(len(c1) == 2 and "mkdir -p /data2/run_catalog_archive/.manifests" in c1[0][0] and "h1  A/x" in c1[0][1] and "h3  B/z" in c1[0][1], "verify_many: one upload that creates the manifest directory, with every hash line: %s" % [c[0] for c in c1])
        check("sha256sum -c --quiet .manifests/ALL.sha256" in c1[1][1] and "A B" in c1[1][1] and r1["A"][0] and r1["B"][0], "verify_many: one remote script for all folders, answer parsed")
        check(len(c2) == 1 and c2[0][1].count("mv -n") == 3 and r2 == {"A": "MOVED", "B": "ABSENT", "C": "ERROR"}, "shelter_many: one connection, a mv line per folder, a missing answer is an ERROR: %s %s" % (len(c2), r2))
        # an extra file on the farm side fails the count
        with open(os.path.join(farm.p(DEST), "TAPE_NOID_OLD", "extra.json"), "wb") as fh:
            fh.write(b"extra")
        m3 = run_verify(farm, man_path, DEST, quiet)
        check(not m3["folders"]["TAPE_NOID_OLD"]["verified"], "an extra file on the farm fails the file count")
        os.remove(os.path.join(farm.p(DEST), "TAPE_NOID_OLD", "extra.json"))
        run_verify(farm, man_path, DEST, quiet)
        # an unverified folder must not be sheltered, and a hand-edited 'sheltered' on an unverified folder must not free anything
        run_shelter(farm2, man2_path, quiet)
        m2s = load_manifest(man2_path)
        check(not m2s["folders"]["T999_ABSENT_OLD"].get("sheltered") and "nas" not in m2s["folders"]["T999_ABSENT_OLD"], "an unverified folder is not sheltered")
        m2s["folders"]["T999_ABSENT_OLD"]["sheltered"] = True
        save_manifest(m2s, man2_path)
        todo2, skipped2 = run_free(cat, man2_path, apply=False, now=time.time() + 60, out=quiet)
        check("T999_ABSENT_OLD" not in [n for n, _e, _w in todo2] and any(n == "T999_ABSENT_OLD" and "not verified" in w for n, _e, w in skipped2), "an unverified folder is never freed, even marked sheltered")
        # free before shelter: nothing is deleted, even with apply
        todo, skipped = run_free(cat, man_path, apply=True, now=time.time() + 60, out=quiet)
        check(not todo and all(os.path.isdir(os.path.join(cat, n)) for n in names), "nothing is freed before the NAS copies are sheltered")
        run_shelter(farm, man_path, quiet)
        check(os.path.isdir(farm.p(NAS_ARCHIVE + "/T100_DONE_OLD")) and not os.path.isdir(farm.p(NAS_PROJECT + "/T100_DONE_OLD")), "the mirror copy moved out of project/run_catalog")
        check(not os.path.isdir(farm.p(NAS_PROJECT + "/T999_ABSENT_OLD")) and os.path.isdir(farm.p(NAS_ARCHIVE + "/T999_ABSENT_OLD")), "a second folder is sheltered too")
        mm = load_manifest(man_path)
        check(mm["folders"]["TAPE_NOID_OLD"]["nas"] == "ABSENT" and not mm["folders"]["TAPE_NOID_OLD"]["sheltered"], "a folder with no NAS copy is NOT counted as sheltered")
        # a verification older than a week frees nothing, even when everything else is in order
        todo, skipped = run_free(cat, man_path, apply=False, now=time.time() + 8 * 86400, out=quiet)
        check(not todo and any("older than" in w for _n, _e, w in skipped), "a verification older than a week frees nothing")
        # dry run deletes nothing
        todo, skipped = run_free(cat, man_path, apply=False, now=time.time() + 60, out=quiet)
        check(sorted(n for n, _e, _w in todo) == ["T100_DONE_OLD", "T101_DONE_INTACT", "T999_ABSENT_OLD"] and all(os.path.isdir(os.path.join(cat, n)) for n in names), "dry run lists three folders and deletes nothing")
        check(any(n == "TAPE_NOID_OLD" and "sheltered" in w for n, _e, w in skipped), "the unsheltered folder is skipped with its reason")
        # a folder that GAINED a file after the copy, and one that CHANGED, are skipped; the intact one is removed
        with open(os.path.join(cat, "T100_DONE_OLD", "new_after_copy.json"), "wb") as fh:
            fh.write(b"new")
        with open(os.path.join(cat, "T999_ABSENT_OLD", "a.json"), "ab") as fh:
            fh.write(b"+")
        todo, skipped = run_free(cat, man_path, apply=True, now=time.time() + 60, out=quiet)
        check([n for n, _e, _w in todo] == ["T101_DONE_INTACT"], "folders that gained a file or changed since the copy are skipped, the intact one is removed: %s" % [n for n, _e, _w in todo])
        check(not os.path.isdir(os.path.join(cat, "T101_DONE_INTACT")) and os.path.isdir(os.path.join(cat, "T100_DONE_OLD")) and os.path.isdir(os.path.join(cat, "T999_ABSENT_OLD")),
              "apply removed only the verified, sheltered, unchanged folder")
        check(all(os.path.isdir(os.path.join(cat, n)) for n in ("T100_DONE_FRESH", "T200_OPEN_OLD", "T300_LIVE_POOL", "T777_CHAIN_POOL", "TAPE_NOID_OLD")), "folders outside the plan are untouched")
        # a read error during the copy is a failed copy, not a silent hole
        def broken_open(path, mode="rb"):
            if path.endswith("e.json"):
                raise OSError("simulated read error")
            return open(path, mode)
        farm5 = LocalFarm(os.path.join(td, "farm5"))
        man5 = run_copy(farm5, rows, cat, os.path.join(td, "m5.json"), DEST, quiet, opener=broken_open)
        def pipe_open(path, mode="rb"):
            if path.endswith("e.json"):
                raise BrokenPipeError("simulated broken pipe")
            return open(path, mode)
        raises(BrokenPipeError, lambda: run_copy(LocalFarm(os.path.join(td, "farm6")), rows, cat, os.path.join(td, "m6.json"), DEST, quiet, opener=pipe_open), "a broken connection stops the whole batch")
        check(not man5["folders"]["T999_ABSENT_OLD"]["copied"] and man5["folders"]["T999_ABSENT_OLD"]["errors"], "a file that cannot be read marks the folder as not copied")
        m5v = run_verify(farm5, os.path.join(td, "m5.json"), DEST, quiet)
        check(not m5v["folders"]["T999_ABSENT_OLD"]["verified"], "a folder that was not copied cleanly is not verified")
        # not enough room on the farm
        poor = LocalFarm(os.path.join(td, "poor"), free=100)
        raises(SystemExit, lambda: run_copy(poor, rows, cat, os.path.join(td, "m4.json"), DEST, quiet), "a farm volume without room (1.3x) refuses the copy")
        check(is_protected("EURUSD_KOPILKA_2022_2026", frozenset()) and not is_protected("EURUSD_KOPILKA_V4_2022_2026", frozenset()), "the live-family donor folder is protected, its neighbour is not")
        # a folder the lab reads by name is never freed, even when the manifest says verified and sheltered
        farm9 = LocalFarm(os.path.join(td, "farm9"))
        man9_path = os.path.join(td, "manifest9.json")
        prot_rows = [dict(by["T215_PASSPORT_FAKE"], candidate=True), dict(by["T400_REGISTRY_SRC"], candidate=True)]
        run_copy(farm9, prot_rows, cat, man9_path, DEST, quiet)
        run_verify(farm9, man9_path, DEST, quiet)
        m9 = load_manifest(man9_path)
        check(sorted(m9["folders"]) == ["T215_PASSPORT_FAKE", "T400_REGISTRY_SRC"] and all(e["verified"] for e in m9["folders"].values()), "the protected folders were copied and verified for the test")
        for ent in m9["folders"].values():
            ent["sheltered"] = True
        save_manifest(m9, man9_path)
        said9 = []
        todo9, skipped9 = run_free(cat, man9_path, apply=True, now=time.time() + 60, out=said9.append)
        check(not todo9 and sorted(n for n, _e, _w in skipped9) == ["T215_PASSPORT_FAKE", "T400_REGISTRY_SRC"] and all(w.startswith("protected") for _n, _e, w in skipped9),
              "--free skips a protected folder even when it is verified, sheltered and unchanged: %s" % [(n, w) for n, _e, w in skipped9])
        check(os.path.isdir(os.path.join(cat, "T215_PASSPORT_FAKE")) and os.path.isdir(os.path.join(cat, "T400_REGISTRY_SRC")), "protected folders survive --free --apply")
        check(any("kept on C: 2 folders" in m for m in said9) and not any("skipped T215_PASSPORT_FAKE" in m for m in said9), "the summary says how many folders stay, without 2 lines per folder: %s" % said9)
        # --- a locked file does not kill the run; an interrupted folder is finished by the next run (18.10: WinError 32 on a file a reader held)
        root2 = os.path.join(td, "repo2")
        cat2 = os.path.join(root2, "run_catalog")
        names2 = ("T600_HALF_OLD", "T601_LOCK_OLD", "T602_FREE_OLD", "T603_GAIN_OLD", "T604_GONE_FILE_OLD")
        for n in names2:
            _mk(root2, n, {"a.json": b"aaaa", "sub/b.json": b"bb", "c.json": b"cccccc"}, 30, now)
        man2c = {"folders": {}}
        for n in names2:
            files2 = []
            for rel in ("a.json", "sub/b.json", "c.json"):
                st2 = os.stat(os.path.join(cat2, n, *rel.split("/")))
                files2.append([n + "/" + rel, st2.st_size, "h", st2.st_mtime])      # a manifest path starts with the folder name
            man2c["folders"][n] = {"files": files2, "bytes": sum(f[1] for f in files2), "verified": True,
                                   "verified_at": time.strftime("%Y-%m-%d %H:%M:%S"), "sheltered": True}
        man2c_path = os.path.join(td, "manifest_free2.json")
        save_manifest(man2c, man2c_path)
        t_now = time.time() + 60
        # a crash left half of T600 deleted (sidecar names it), T604 lost a file with NO trace, T603 is marked but GAINED a file
        os.remove(os.path.join(cat2, "T600_HALF_OLD", "sub", "b.json"))
        os.remove(os.path.join(cat2, "T604_GONE_FILE_OLD", "sub", "b.json"))
        with open(os.path.join(cat2, "T603_GAIN_OLD", "extra.json"), "wb") as fh:
            fh.write(b"x")
        _save_freeing(man2c_path, {"T600_HALF_OLD": "2026-10-17 22:25:00", "T603_GAIN_OLD": "2026-10-17 22:25:00"})
        check(load_freeing(man2c_path) == {"T600_HALF_OLD": "2026-10-17 22:25:00", "T603_GAIN_OLD": "2026-10-17 22:25:00"}, "the sidecar round-trips")
        with open(_freeing_path(man2c_path + ".junk"), "w") as fh:
            fh.write("{not json")
        check(load_freeing(man2c_path + ".junk") == {}, "a damaged sidecar reads as empty, never as a crash")
        todo2c, skipped2c = run_free(cat2, man2c_path, apply=False, now=t_now, out=quiet)
        check(sorted(n for n, _e, _w in todo2c) == ["T600_HALF_OLD", "T601_LOCK_OLD", "T602_FREE_OLD"],
              "an interrupted folder (named in the sidecar, files only missing) is planned again: %s" % [n for n, _e, _w in todo2c])
        sk2c = dict((n, w) for n, _e, w in skipped2c)
        check("changed locally" in sk2c.get("T603_GAIN_OLD", ""), "a marked folder that GAINED a file still blocks")
        check("changed locally" in sk2c.get("T604_GONE_FILE_OLD", ""), "a missing file WITHOUT the sidecar mark is still a change")
        # a file that is still here and was changed blocks even in an interrupted folder
        with open(os.path.join(cat2, "T600_HALF_OLD", "a.json"), "ab") as fh:
            fh.write(b"+")
        todo2d, skipped2d = run_free(cat2, man2c_path, apply=False, now=t_now, out=quiet)
        check("T600_HALF_OLD" not in [n for n, _e, _w in todo2d], "a changed file in an interrupted folder blocks")
        with open(os.path.join(cat2, "T600_HALF_OLD", "a.json"), "wb") as fh:
            fh.write(b"aaaa")
        os.utime(os.path.join(cat2, "T600_HALF_OLD", "a.json"), (man2c["folders"]["T600_HALF_OLD"]["files"][0][3],) * 2)
        # the lock: T601 is held, the run goes on, the others are removed, the held one keeps its mark
        real_rmtree = shutil.rmtree
        tries = {"n": 0}

        def locked_rmtree(path, onerror=None):
            if str(path).endswith("T601_LOCK_OLD"):
                tries["n"] += 1
                raise PermissionError("simulated WinError 32")
            return real_rmtree(path, onerror=onerror)

        said2 = []
        shutil.rmtree = locked_rmtree
        try:
            todo2e, _sk = run_free(cat2, man2c_path, apply=True, now=t_now, out=said2.append, retries=2, wait_s=0.0)
        finally:
            shutil.rmtree = real_rmtree
        check(not os.path.isdir(os.path.join(cat2, "T600_HALF_OLD")) and not os.path.isdir(os.path.join(cat2, "T602_FREE_OLD")) and os.path.isdir(os.path.join(cat2, "T601_LOCK_OLD")),
              "a locked folder stays, the interrupted one and the free one are removed")
        check(tries["n"] == 2, "a locked folder is tried exactly `retries` times, got %d" % tries["n"])
        check(any("LOCKED, left on C: T601_LOCK_OLD" in m for m in said2) and any("1 of 3 folders left" in m for m in said2), "the run says which folder it left and how many: %s" % said2)
        fr = load_freeing(man2c_path)
        check("T601_LOCK_OLD" in fr and "T600_HALF_OLD" not in fr and "T602_FREE_OLD" not in fr and "T603_GAIN_OLD" in fr, "the sidecar keeps the held and untouched marks and drops the finished: %s" % fr)
        m2f = load_manifest(man2c_path)
        check(m2f["folders"]["T600_HALF_OLD"].get("freed_at") and m2f["folders"]["T602_FREE_OLD"].get("freed_at") and not m2f["folders"]["T601_LOCK_OLD"].get("freed_at"), "freed_at is written for removed folders only")
        # a lock that goes away: the second attempt removes it
        calls2 = {"n": 0}

        def flaky_rmtree(path, onerror=None):
            if str(path).endswith("T601_LOCK_OLD") and calls2["n"] < 1:
                calls2["n"] += 1
                raise PermissionError("simulated WinError 32")
            return real_rmtree(path, onerror=onerror)

        said3 = []
        shutil.rmtree = flaky_rmtree
        try:
            run_free(cat2, man2c_path, apply=True, now=t_now, out=said3.append, retries=3, wait_s=0.0)
        finally:
            shutil.rmtree = real_rmtree
        check(not os.path.isdir(os.path.join(cat2, "T601_LOCK_OLD")) and any("attempt 1 of 3" in m for m in said3) and "T601_LOCK_OLD" not in load_freeing(man2c_path),
              "a lock that goes away is retried and the folder is removed: %s" % said3)
        # 18.10.2026 follow-ups: the effective champions are protected, links are not freed, a restore verifies and un-frees
        fake_champs = types.SimpleNamespace(all_effective=lambda: [{"symbol": "USDCHF", "catalog": "V9_FAKE_CONS", "family": None}, {"symbol": "XXX", "catalog": "T215_PASSPORT_FAKE", "family": "V9_FAKE_FAMILY"}, {"symbol": "BAD"}])
        check(effective_champion_catalogs(fake_champs) == {"V9_FAKE_CONS", "T215_PASSPORT_FAKE", "V9_FAKE_FAMILY"}, "the effective champions' catalogs and families are collected (a malformed entry adds nothing): %s" % effective_champion_catalogs(fake_champs))
        check(effective_champion_catalogs(types.SimpleNamespace(all_effective=lambda: 1 / 0)) == set(), "a resolver that fails protects nothing extra and does not crash")
        rn2 = registry_names(cat0, extra={"V9_FAKE_CONS"})
        check("V9_FAKE_CONS" in rn2 and "T401_REGISTRY_CAT" in rn2, "extra champion folders join the registry's own names: %s" % sorted(rn2))
        check("V9_FAKE_CONS" in registry_names(os.path.join(td, "nowhere"), extra={"V9_FAKE_CONS"}), "extra names survive a missing registry file")
        check(is_protected("V9_FAKE_CONS", rn2) and not classify("V9_FAKE_CONS", {}, 400, "", "", registry=rn2)[0], "a folder of the T187 list's champion is never a candidate, however old")
        real_lstat = os.lstat
        os.lstat = lambda p_: types.SimpleNamespace(st_mode=stat.S_IFLNK | 0o777, st_file_attributes=0)         # a symlink as the platform reports it, whatever this machine may create
        try:
            check(is_link("any_path"), "a symlink (mode S_IFLNK, no reparse attribute) is a link")
        finally:
            os.lstat = real_lstat
        lk = os.path.join(td, "linkcat")
        os.makedirs(os.path.join(td, "elsewhere", "REF_DATA"))
        with open(os.path.join(td, "elsewhere", "REF_DATA", "x.json"), "wb") as fh:
            fh.write(b"x")
        os.makedirs(lk)
        made = {}
        try:
            os.symlink(os.path.join(td, "elsewhere", "REF_DATA"), os.path.join(lk, "REF_SYM"), target_is_directory=True)
            made["REF_SYM"] = True
        except (OSError, NotImplementedError):
            pass
        r_ = subprocess.run(["cmd", "/c", "mklink", "/J", os.path.join(lk, "REF_JUNC"), os.path.join(td, "elsewhere", "REF_DATA")], capture_output=True)
        if r_.returncode == 0:
            made["REF_JUNC"] = True
        if made:
            for ln_ in made:
                check(is_link(os.path.join(lk, ln_)), "%s is a link" % ln_)
            check(not is_link(os.path.join(td, "elsewhere", "REF_DATA")) and not is_link(os.path.join(td, "nowhere_at_all")), "a directory and a missing path are not links")
            lman = os.path.join(td, "linkman.json")
            ents_ = {}
            for ln_ in made:
                ents_[ln_] = {"verified": True, "sheltered": True, "bytes": 1, "verified_at": time.strftime("%Y-%m-%d %H:%M:%S"), "copied": True,
                              "files": [[ln_ + "/x.json", 1, hashlib.sha256(b"x").hexdigest(), 0.0]]}
            save_manifest({"folders": ents_}, lman)
            todo_l, skipped_l = run_free(lk, lman, apply=False, now=time.time() + 60, out=quiet)
            check(not todo_l and len(skipped_l) == len(made) and all("a link" in s_[2] for s_ in skipped_l), "run_free lists a link as skipped with the reason, never as removable: %s" % skipped_l)
            run_free(lk, lman, apply=True, now=time.time() + 60, out=quiet)
            check(os.path.isfile(os.path.join(td, "elsewhere", "REF_DATA", "x.json")) and not any(v_.get("freed_at") for v_ in load_manifest(lman)["folders"].values()),
                  "an applied free leaves the data behind a link alone and does not stamp it freed")
            if "REF_JUNC" in made:
                jn_ = os.path.join(cat0, "REF_LINK")
                subprocess.run(["cmd", "/c", "mklink", "/J", jn_, os.path.join(td, "elsewhere", "REF_DATA")], capture_output=True)
                try:
                    rows_l = make_plan(root, now=now)
                finally:
                    if os.path.lexists(jn_):
                        os.rmdir(jn_)
                check(os.path.isfile(os.path.join(td, "elsewhere", "REF_DATA", "x.json")) and "REF_LINK" not in {r_["name"] for r_ in rows_l}, "make_plan never lists a junction in the catalog as a folder to move")
        else:
            print("catalog_to_farm self-test: links cannot be created here, the link checks are skipped")
        rcat = os.path.join(td, "restorecat")
        os.makedirs(rcat)
        rfarm = LocalFarm(os.path.join(td, "rfarm"))
        os.makedirs(rfarm.p(DEST + "/R_ONE"))
        os.makedirs(rfarm.p(DEST + "/R_ONE/sub"))
        for rel_, data_ in (("a.json", b"aaa"), ("sub/b.json", b"bbbb")):
            with open(rfarm.p(DEST + "/R_ONE/" + rel_), "wb") as fh:
                fh.write(data_)
        rman = os.path.join(td, "rman.json")
        save_manifest({"folders": {"R_ONE": {"freed_at": "2026-10-17 22:00:00", "files": [["R_ONE/a.json", 3, hashlib.sha256(b"aaa").hexdigest(), 0.0], ["R_ONE/sub/b.json", 4, hashlib.sha256(b"bbbb").hexdigest(), 0.0]]}}}, rman)
        said_r = []
        run_restore(rfarm, "R_ONE", rcat, DEST, said_r.append, rman)
        mr = load_manifest(rman)["folders"]["R_ONE"]
        check(open(os.path.join(rcat, "R_ONE", "sub", "b.json"), "rb").read() == b"bbbb" and "freed_at" not in mr and mr.get("restored_at"), "a restore brings the files back, drops the freed mark and stamps restored_at: %s" % said_r)
        check(any("2 files verified" in m for m in said_r), "the restore says it verified the files against the manifest: %s" % said_r)
        with open(rfarm.p(DEST + "/R_ONE/a.json"), "wb") as fh:
            fh.write(b"AAA")
        shutil.rmtree(os.path.join(rcat, "R_ONE"))
        raises(SystemExit, lambda: run_restore(rfarm, "R_ONE", rcat, DEST, quiet, rman), "a farm copy that differs from the manifest is a RESTORE MISMATCH, not a success")
    if bad:
        print("catalog_to_farm self-test: FAILED")
        for m in bad:
            print("  -", m)
        return 1
    print("catalog_to_farm self-test: OK")
    return 0


if __name__ == "__main__":
    sys.exit(main())
