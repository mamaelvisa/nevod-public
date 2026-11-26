# -*- coding: utf-8 -*-
"""COPY THE D: DATA FOLDERS TO THE FARM AND VERIFY THEM (the operator's word of 25.10.2026: «да, копируй на ферму»).

WHY. The nightly mirror scripts/backup_to_nas.ps1 copies only the project folder and leaves out every junction, and the junction
targets on D: (tick_cache, tick_cache_duka) plus the other Nevod_* folders of D: were never copied anywhere (measured 25.10: the
farm has only DERIVED copies - 29 GB of folded history tapes against 100 GB of raw Dukascopy pieces, a tick cache that lacks
XAUUSD / XAGUSD / CHFJPY, and no YEAR_VERIFY with the MT5 tester agent logs, which exist nowhere else).

WHAT. robocopy over SMB into \\192.0.2.40\fast\d_backup_2510\<folder> (= /data2/share/d_backup_2510/<folder> on the farm; first version was
one tar stream through ssh, 10 MB/s, replaced the same day; files equal in size and time are skipped, so a re-run resumes); NOTHING is deleted on either side, and a folder that is already there is
overwritten file by file (idempotent). VERIFY after each folder: file count and total bytes of the source against the farm, plus
SHA-256 of the 4 largest and 8 evenly spaced files of the folder. A folder that fails verification stays marked FAILED in the state
file and the run goes on to the next one; the exit code is 1 if any folder failed. A source that changes during the copy (the live
tick cache) is reported as a count/bytes difference with the numbers, not hidden.

    python -X utf8 scripts/d_to_farm.py --self-test
    python -X utf8 scripts/d_to_farm.py --list
    python -X utf8 scripts/d_to_farm.py --run [--only NAME[,NAME]] [--dry]
State: logs/d_backup_state.json (done / failed per folder); log: logs/d_backup.log.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
try:
    import winquiet  # noqa: F401  (under pythonw the children of this task get no console window)
except Exception:     # never let a cosmetic import stop a backup
    pass
STATE = os.path.join(ROOT, "logs", "d_backup_state.json")
LOG = os.path.join(ROOT, "logs", "d_backup.log")
SSH_KEY = "C:/Users/USER/.ssh/id_rsa"
KNOWN = "C:/Users/USER/.ssh/known_hosts"
HOST = "worker@192.0.2.40"
DEST = "/data2/share/d_backup_2510"            # = \\192.0.2.40\fast\d_backup_2510 (the share "fast" is /data2/share)
SMB_DEST = r"\\192.0.2.40\fast\d_backup_2510"
#: measured 25.10: one tar stream through ssh from Windows gave 10 MB/s (the ssh process spends more than one core on 4 KB pipe reads),
#: robocopy over SMB 48 MB/s on a single file while the ssh stream was still running
ROBO_FLAGS = ["/E", "/COPY:DAT", "/DCOPY:T", "/MT:16", "/R:2", "/W:2", "/NP", "/NFL", "/NDL", "/NJH", "/NJS"]
SRC_DRIVE = "D:/"
MIN_FREE_GB = 300
#: priority order: what exists nowhere else first
FOLDERS = [
    "Nevod_run_catalog_archive",       # YEAR_VERIFY with the MT5 tester agent logs: the only copy
    "Nevod_tick_cache",                # the working tick cache incl. XAUUSD / XAGUSD / CHFJPY that the farm lacks
    "Nevod_tick_cache_duka",           # Dukascopy ticks 2022-2026
    "Nevod_tick_cache_duka_hist",      # raw Dukascopy history 2010-2022 (100 GB)
    "Nevod_scratch_archive",           # gold studies remote_out
]
MINI = ["Nevod_robo_bars", "Nevod_duka_bars"]   # for the judged mini-run (tiny)
#: the DAILY sync (--sync, a scheduled task since 25.10, the operator's word «ставь ежедневную копию D: на ферму»): what is worth keeping a copy of;
#: robocopy /E without /MIR or /PURGE, so a file deleted on D: stays on the farm; the scratch folders (Nevod_t586_scratch) are not copied
SYNC_FOLDERS = FOLDERS + MINI
SYNC_MIN_FREE_GB = 100
SYNC_SHA_SAMPLES = 3
#: bsdtar of Windows handles "D:/" paths; the GNU tar of Git for Windows would read "D:" as a remote host without --force-local
TAR = "C:/Windows/System32/tar.exe" if os.path.exists("C:/Windows/System32/tar.exe") else "tar"
SSH = ["ssh", "-i", SSH_KEY, "-o", "UserKnownHostsFile=" + KNOWN, "-o", "BatchMode=yes", "-o", "ConnectTimeout=30",
       "-o", "Compression=no", "-c", "aes128-gcm@openssh.com", HOST]


def log(msg: str) -> None:
    line = "%s  %s" % (time.strftime("%Y-%m-%d %H:%M:%S"), msg)
    print(line, flush=True)
    try:
        with open(LOG, "a", encoding="utf-8") as f:
            f.write(line + "\n")
    except OSError:
        pass


def local_census(path: str) -> tuple:
    """(file count, total bytes, sorted list of (size, relpath)); junctions are not followed."""
    n = 0
    tot = 0
    files = []
    for dp, dn, fn in os.walk(path):
        dn[:] = [d for d in dn if not (os.lstat(os.path.join(dp, d)).st_file_attributes & 0x400)] if os.name == "nt" else dn
        for f in fn:
            p = os.path.join(dp, f)
            try:
                s = os.lstat(p).st_size
            except OSError:
                continue
            n += 1
            tot += s
            files.append((s, os.path.relpath(p, path).replace("\\", "/")))
    return n, tot, files


def pick_samples(files: list) -> list:
    """The 4 largest and 8 evenly spaced files (by the sorted relpath), deterministic."""
    if not files:
        return []
    big = [r for s, r in sorted(files, key=lambda t: (-t[0], t[1]))[:4]]
    rel = sorted(r for s, r in files)
    step = max(1, len(rel) // 8)
    spaced = rel[::step][:8]
    out = []
    for r in big + spaced:
        if r not in out:
            out.append(r)
    return out


def sha256_file(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for blk in iter(lambda: f.read(8 << 20), b""):
            h.update(blk)
    return h.hexdigest()


def compare(local_n: int, local_bytes: int, remote_n: int, remote_bytes: int, sha_pairs: list, allow_extra: bool = False) -> tuple:
    """(ok, reasons). sha_pairs = [(relpath, local_sha, remote_sha_or_None)]. allow_extra=True is the rule of a NON-PURGING daily copy: the
    farm may hold MORE than D: (files deleted on D: stay there), never less."""
    why = []
    if (local_n > remote_n) if allow_extra else (local_n != remote_n):
        why.append("file count %d local vs %d farm" % (local_n, remote_n))
    if (local_bytes > remote_bytes) if allow_extra else (local_bytes != remote_bytes):
        why.append("bytes %d local vs %d farm" % (local_bytes, remote_bytes))
    for rel, a, b in sha_pairs:
        if b is None:
            why.append("sha missing on the farm: %s" % rel)
        elif a != b:
            why.append("sha differs: %s" % rel)
    return (not why), why


def load_state() -> dict:
    try:
        with open(STATE, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def save_state(st: dict) -> None:
    tmp = STATE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(st, f, ensure_ascii=False, indent=1)
    os.replace(tmp, STATE)


def ssh_out(cmd: str, runner=subprocess.run, timeout=3600) -> str:
    r = runner(SSH + [cmd], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout)
    return r.stdout


def farm_free_gb(runner=subprocess.run) -> float:
    out = ssh_out("df -BG --output=avail /data2 | tail -1", runner, 60).strip().rstrip("G")
    try:
        return float(out)
    except ValueError:
        return -1.0


def remote_census(name: str, samples: list, runner=subprocess.run) -> tuple:
    d = "%s/%s" % (DEST, name)
    cmd = ("cd '%s' && find . -type f | wc -l && find . -type f -printf '%%s\\n' | awk '{s+=$1} END{printf \"%%d\\n\", s}'" % d)
    out = ssh_out(cmd, runner).split()
    n, b = (int(out[0]), int(out[1])) if len(out) >= 2 else (-1, -1)
    shas = {}
    if samples:
        quoted = " ".join("'%s'" % s.replace("'", "'\\''") for s in samples)
        o = ssh_out("cd '%s' && sha256sum %s 2>/dev/null" % (DEST, quoted), runner)
        for line in o.splitlines():
            parts = line.split(None, 1)
            if len(parts) == 2:
                shas[parts[1].strip().lstrip("*")] = parts[0]
    return n, b, shas


def newest_samples(path: str, k: int) -> list:
    """The k most recently written files of a folder (relative paths): what a daily sync has just copied."""
    found = []
    for dp, dn, fn in os.walk(path):
        for f in fn:
            full = os.path.join(dp, f)
            try:
                found.append((os.lstat(full).st_mtime, os.path.relpath(full, path).replace("\\", "/")))
            except OSError:
                pass
    return [r for t, r in sorted(found, reverse=True)[:k]]


def copy_folder(name: str, dry: bool = False, runner=subprocess.run, popen=subprocess.Popen, light: bool = False) -> dict:
    src = SRC_DRIVE + name
    t0 = time.time()
    n, tot, files = local_census(src)
    log("%s: source %d files, %.2f GB" % (name, n, tot / 1e9))
    rec = {"name": name, "src_files": n, "src_bytes": tot, "started": time.strftime("%Y-%m-%d %H:%M:%S")}
    if dry:
        rec["status"] = "dry"
        return rec
    ssh_out("mkdir -p '%s/%s'" % (DEST, name), runner, 120)
    # robocopy over SMB (multi-threaded; files equal in size and time are skipped, so a re-run resumes); exit codes under 8 are success
    proc = popen(["robocopy", SRC_DRIVE + name, SMB_DEST + "\\" + name] + ROBO_FLAGS, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    rc = proc.wait()
    rec["copy_rc"] = rc
    rec["copy_seconds"] = round(time.time() - t0, 1)
    samples = newest_samples(src, SYNC_SHA_SAMPLES) if light else pick_samples(files)
    rn, rb, rsh = remote_census(name, ["%s/%s" % (name, s) for s in samples], runner)
    pairs = []
    for s in samples:
        key = "%s/%s" % (name, s)
        try:
            ls = sha256_file(os.path.join(SRC_DRIVE, name, s))
        except OSError:
            ls = "unreadable"
        pairs.append((s, ls, rsh.get(key) or rsh.get("./" + key)))
    # the farm census is taken inside DEST/name, so its relpaths carry no folder prefix: count/bytes compare directly
    ok, why = compare(n, tot, rn, rb, pairs, allow_extra=light)
    if rc >= 8:
        ok = False
        why.append("robocopy return code %s (8 and above is a failure)" % rc)
    rec.update({"farm_files": rn, "farm_bytes": rb, "samples": len(pairs), "status": "done" if ok else "FAILED", "why": why})
    log("%s: %s in %.0f s (%.1f MB/s)%s" % (name, rec["status"], time.time() - t0, tot / 1e6 / max(1.0, time.time() - t0),
                                           ("; " + "; ".join(why)) if why else ""))
    return rec


def run(only: list | None, dry: bool, runner=subprocess.run, popen=subprocess.Popen, folders=None) -> int:
    names = only or (folders or FOLDERS)
    if not dry:
        free = farm_free_gb(runner)
        log("farm /data2 free: %.0f GB (floor %d)" % (free, MIN_FREE_GB))
        if free < MIN_FREE_GB:
            log("not enough free space on the farm - stop")
            return 2
    st = load_state()
    bad = 0
    for name in names:
        if not os.path.isdir(SRC_DRIVE + name):
            log("%s: not on D: - skipped" % name)
            continue
        if st.get(name, {}).get("status") == "done" and not only:
            log("%s: already done - skipped" % name)
            continue
        rec = copy_folder(name, dry, runner, popen)
        if not dry:
            st[name] = rec
            save_state(st)
        if rec.get("status") == "FAILED":
            bad += 1
    log("finished: %d failed" % bad)
    return 1 if bad else 0


def sync(runner=subprocess.run, popen=subprocess.Popen, notify=None, folders=None) -> int:
    """The DAILY copy: every folder of SYNC_FOLDERS present on D:, robocopy (new and changed files only, nothing purged), then the light
    check (file count, total bytes, SHA-256 of the 3 newest files). A folder whose census differs after the copy gets ONE more pass (the live
    tick cache grows while it is copied); a folder still different is FAILED and assistant gets one warning with the numbers. Exit 0 / 1 / 2 (no space)."""
    free = farm_free_gb(runner)
    log("sync: farm /data2 free %.0f GB (floor %d)" % (free, SYNC_MIN_FREE_GB))
    if free < SYNC_MIN_FREE_GB:
        msg = "Ежедневная копия D: на ферму пропущена: на ферме свободно %.0f ГБ при поле %d (или ферма не отвечает)." % (free, SYNC_MIN_FREE_GB)
        log(msg)
        _notify(notify, msg)
        return 2
    results = {}
    bad = []
    for name in (folders or SYNC_FOLDERS):
        if not os.path.isdir(SRC_DRIVE + name):
            continue
        rec = copy_folder(name, False, runner, popen, light=True)
        if rec.get("status") != "done":
            rec = copy_folder(name, False, runner, popen, light=True)
        results[name] = {k: rec.get(k) for k in ("status", "src_files", "farm_files", "src_bytes", "farm_bytes", "why")}
        if rec.get("status") != "done":
            bad.append("%s: %s" % (name, "; ".join(rec.get("why") or ["?"])))
    st = load_state()
    st["_sync"] = {"at": time.strftime("%Y-%m-%d %H:%M:%S"), "failed": len(bad), "results": results}
    save_state(st)
    log("sync finished: %d folders, %d failed" % (len(results), len(bad)))
    if bad:
        _notify(notify, "Ежедневная копия D: на ферму: расхождение после двух проходов: " + " | ".join(bad)[:600])
        return 1
    return 0


def _notify(notify, text: str) -> None:
    try:
        if notify is None:
            import stan_alert
            notify = lambda t: stan_alert.notify("d_to_farm.py", t, severity="warn")
        notify(text)
    except Exception as exc:     # an alert helper must never take the backup down
        log("notify failed: %s" % exc)


def self_test() -> int:
    global LOG
    LOG = os.devnull          # the self-test must not write its stub lines into the real log (25.10: it did, from preflight)
    ok = True

    def chk(c, msg):
        nonlocal ok
        print(("ok   " if c else "FAIL ") + msg)
        ok = ok and c
    good, why = compare(10, 100, 10, 100, [("a", "x", "x")])
    chk(good and not why, "equal census and sha -> ok")
    for args, label in [((10, 100, 9, 100, []), "count"), ((10, 100, 10, 99, []), "bytes"),
                        ((10, 100, 10, 100, [("a", "x", "y")]), "sha"), ((10, 100, 10, 100, [("a", "x", None)]), "missing sha")]:
        g, w = compare(*args)
        chk((not g) and bool(w), "mismatch of %s is reported" % label)
    g_extra, _ = compare(10, 100, 12, 150, [("a", "x", "x")], allow_extra=True)
    g_less, w_less = compare(10, 100, 9, 100, [], allow_extra=True)
    g_strict, _ = compare(10, 100, 12, 150, [])
    chk(g_extra and (not g_less) and (not g_strict), "non-purging rule: the farm may hold more (ok), never less, and the strict rule still refuses extras")
    files = [(i * 10, "f%02d" % i) for i in range(40)]
    s = pick_samples(files)
    chk(s[:4] == ["f39", "f38", "f37", "f36"] and len(s) == len(set(s)) and len(s) <= 12, "samples: 4 largest first, no repeats, at most 12")
    chk(pick_samples([]) == [], "no files -> no samples")
    chk(FOLDERS[0] == "Nevod_run_catalog_archive", "the irreplaceable folder goes first")
    cmd = " ".join(SSH)
    chk("BatchMode=yes" in cmd and "192.0.2.40" in cmd, "ssh command is non-interactive and points at the farm")

    class R:
        def __init__(self, out):
            self.stdout = out
            self.returncode = 0
    calls = []

    def stub(cmd, **kw):
        calls.append(cmd[-1] if isinstance(cmd, list) else cmd)
        c = calls[-1]
        if "df -BG" in c:
            return R("100G\n")
        return R("")
    rc = run(None, False, runner=stub, folders=["Nevod_run_catalog_archive"])
    chk(rc == 2, "a farm with 100 GB free is refused (floor %d GB) and nothing is copied" % MIN_FREE_GB)
    chk(all("tar -C" not in c for c in calls), "the refusal happens before any copy")
    # copy_folder with stubs: robocopy exit codes (1 = copied, 8 = failed), the census and sha lines come back equal
    def stub2(cmd, **kw):
        c = cmd[-1] if isinstance(cmd, list) else cmd
        return R("x  Nevod_t/a\n" if "sha256sum" in c else "1\n10\n")

    class P:
        def __init__(self, code):
            self.code = code
            self.args = None

        def wait(self):
            return self.code
    seen = []
    global local_census, sha256_file, newest_samples, load_state, save_state
    keep_c, keep_s = local_census, sha256_file
    local_census = lambda path: (1, 10, [(10, "a")])
    sha256_file = lambda path: "x"
    try:
        r1 = copy_folder("Nevod_t", False, stub2, lambda a, **kw: (seen.append(a), P(1))[1])
        r2 = copy_folder("Nevod_t", False, stub2, lambda a, **kw: P(8))
    finally:
        local_census, sha256_file = keep_c, keep_s
    chk(r1["status"] == "done" and seen and seen[0][0] == "robocopy" and "/MT:16" in seen[0] and seen[0][2].endswith("\\Nevod_t"),
        "robocopy exit 1 with equal census -> done; the command is a multi-threaded robocopy into the share")
    chk(r2["status"] == "FAILED" and any("robocopy return code 8" in w for w in r2["why"]), "robocopy exit 8 -> FAILED with the reason")
    # sync with stubs: low free space -> 2 and one alert; equal census -> 0; a census that never agrees -> 1 and one alert
    alerts = []
    def stub_low(cmd, **kw):
        c = cmd[-1] if isinstance(cmd, list) else cmd
        return R("50G\n" if "df -BG" in c else "")
    chk(sync(stub_low, lambda a, **kw: P(1), notify=alerts.append, folders=["Nevod_t"]) == 2 and len(alerts) == 1, "sync: too little free space on the farm -> 2 and ONE alert")

    def stub_ok(cmd, **kw):
        c = cmd[-1] if isinstance(cmd, list) else cmd
        if "df -BG" in c:
            return R("900G\n")
        return R("x  Nevod_t/a\n" if "sha256sum" in c else "1\n10\n")
    def stub_bad(cmd, **kw):
        c = cmd[-1] if isinstance(cmd, list) else cmd
        if "df -BG" in c:
            return R("900G\n")
        return R("x  Nevod_t/a\n" if "sha256sum" in c else "1\n5\n")
    keep = (local_census, sha256_file, newest_samples, os.path.isdir, load_state, save_state)
    saved = {}
    local_census = lambda path: (1, 10, [(10, "a")])
    sha256_file = lambda path: "x"
    newest_samples = lambda path, k: ["a"]
    os.path.isdir = lambda p: True
    load_state = lambda: {}
    save_state = lambda st: saved.update(st)
    try:
        alerts2 = []
        rc_ok = sync(stub_ok, lambda a, **kw: P(1), notify=alerts2.append, folders=["Nevod_t"])
        alerts3 = []
        rc_bad = sync(stub_bad, lambda a, **kw: P(1), notify=alerts3.append, folders=["Nevod_t"])
    finally:
        local_census, sha256_file, newest_samples, os.path.isdir, load_state, save_state = keep
    chk(rc_ok == 0 and not alerts2, "sync: equal census -> 0, no alert")
    chk(rc_bad == 1 and len(alerts3) == 1 and "расхождение" in alerts3[0], "sync: a census that never agrees -> 1 and ONE alert with the numbers")
    chk("_sync" in saved and saved["_sync"]["failed"] == 1, "sync writes its result into the state file")
    print("SELF-TEST", "PASS" if ok else "FAIL")
    return 0 if ok else 1


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--list", action="store_true")
    ap.add_argument("--run", action="store_true")
    ap.add_argument("--sync", action="store_true", help="the daily copy (scheduled task NevodDToFarm): new and changed files only, light check, one alert on a mismatch")
    ap.add_argument("--only", default="")
    ap.add_argument("--dry", action="store_true")
    a = ap.parse_args()
    if a.self_test:
        return self_test()
    if a.list:
        st = load_state()
        for n in FOLDERS + MINI:
            print("%-32s %s" % (n, st.get(n, {}).get("status", "-")))
        return 0
    if a.sync:
        return sync()
    if a.run:
        return run([x for x in a.only.split(",") if x] or None, a.dry)
    ap.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
