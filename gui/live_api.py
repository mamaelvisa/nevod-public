# -*- coding: utf-8 -*-
"""NEVOD-LIVE control room - the backend of the live-bots window (T-541).

WHAT. One JSON API over the pieces the live layer already has: the manifest (C:\\MT5Live\\autostart.json), the
bots' alerts.log heartbeats, the watchdog's gateway helpers, scripts/live_pause.py (the durable stop and the resume),
scripts/live_recovery.ps1 (the ONE owner of bot starts, T-197), scripts/live_family_from_card.py (card -> live config)
and scripts/live_swap.py (the dry adoption check, T-473). Nothing here decides anything about trading: every action
shells out to the tool that owns it, and every refusal of those tools is passed on as text.

SAFETY (each one is a rule of the live layer, not an invention of the window):
  * DEMO ONLY: a bot whose login is not in live_pause.DEMO_LOGINS is shown, never touched (the real cent account
    37233936 is never flagged, started or edited from here);
  * a stop is the project's pause (stop.flag, wait for the exit, the flag again as the watchdog barrier), never a kill;
  * a start is live_recovery.ps1 - it skips a running bot, a flagged bot and a bot whose last lifecycle ended FATAL;
    a FATAL is started only on an explicit acknowledgement that carries the FATAL line to the operator;
  * a set change builds the config with the project's own converter (live_family_from_card.build), keeps the magic,
    refuses another symbol, shows the diff, runs the dry adoption (live_swap) for a bot with positions, backs the old
    config up and swaps the state folder the way T-473 prescribes (stop -> new state folder -> start -> first
    heartbeat -> rollback on failure);
  * every POST carries confirm=true and the X-Nevod-Live header, the server answers only to its own host name.

Served by gui/live_server.py (127.0.0.1 only); the page is gui/static/live.html.
"""
from __future__ import annotations

import datetime as dt
import io
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time

from flask import Blueprint, jsonify, request

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
for _p in (ROOT, os.path.join(ROOT, "scripts")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import live_family_from_card as FC          # noqa: E402
import live_pause as LP                     # noqa: E402
import live_watchdog as LW                  # noqa: E402

bp = Blueprint("live", __name__)

NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
#: a heartbeat older than this on a RUNNING bot is "stale" (the watchdog's own limit is 900 s)
STALE_SEC = 300.0
#: the heartbeat of a bot with NO process is shown only while it is this fresh (6 h)
HB_SHOW_S = 6 * 3600.0
#: a process younger than this has not had time to write its first heartbeat
FRESH_SEC = 150.0
HEADER = "X-Nevod-Live"


class Ctx:
    """Everything the module touches outside itself, in one place so a test can point it at a fixture."""
    manifest = LP.MANIFEST
    record = LP.RECORD
    live_dir = FC.LIVE_DIR
    root = ROOT
    python = r"C:\Python310\python.exe" if os.path.exists(r"C:\Python310\python.exe") else sys.executable
    jobs_dir = os.path.join(ROOT, "logs", "live_gui")
    champions = os.path.join(ROOT, "run_catalog", "T215_CHAMPIONS", "champions.json")
    fills_dir = os.path.join(ROOT, "data", "live_fills")
    recovery_lock = os.path.join(ROOT, "logs", "live_recovery.lock")
    recovery_ps1 = os.path.join(ROOT, "scripts", "live_recovery.ps1")
    clock = staticmethod(time.time)
    run_step = None          # test hook: (argv, log_file) -> rc ; None = a real subprocess
    scan = None              # test hook: () -> {config_path_lower: (pid, create_time)}
    allowed_hosts = ("127.0.0.1", "localhost", "[::1]")


CTX = Ctx()


class Refusal(Exception):
    """A refusal is a reason, not an error: it goes to the operator as text."""


# ------------------------------------------------------------------------------------------------ small helpers
def norm(path: str) -> str:
    return str(path or "").replace("/", "\\").lower()


def now_str(t: float | None = None) -> str:
    return dt.datetime.fromtimestamp(t if t is not None else CTX.clock()).strftime("%Y-%m-%d %H:%M:%S")


def read_json(path: str):
    with io.open(path, encoding="utf-8-sig") as f:
        return json.load(f)


def write_json_atomic(path: str, obj) -> None:
    tmp = path + ".tmp_gui"
    with io.open(tmp, "w", encoding="utf-8", newline="\n") as f:
        json.dump(obj, f, ensure_ascii=False, indent=2)
        f.write("\n")
    os.replace(tmp, path)


def tail_lines(path: str, nbytes: int = 65536) -> list:
    try:
        with open(path, "rb") as f:
            f.seek(0, os.SEEK_END)
            size = f.tell()
            f.seek(max(0, size - nbytes))
            data = f.read()
    except OSError:
        return []
    lines = data.decode("utf-8", "replace").splitlines()
    return lines[1:] if size > nbytes and lines else lines


def epoch_of(stamp: str) -> float | None:
    try:
        return dt.datetime.strptime(stamp[:19], "%Y-%m-%d %H:%M:%S").timestamp()
    except ValueError:
        return None


_HB = re.compile(r"^(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d) \[INFO\] heartbeat: (.*)$")
_SIDE = re.compile(r"(\d+)o/(\d+)p/(\d+)c")


def parse_heartbeat(line: str) -> dict | None:
    """'... heartbeat: ticks=0 cursor=0 long=12o/0p/0c short=3o/0p/0c realized=685.35 balance=.. equity=.. margin_free=..'"""
    m = _HB.match(line or "")
    if not m:
        return None
    kv = dict(re.findall(r"(\w+)=(\S+)", m.group(2)))
    out = {"ts": m.group(1), "epoch": epoch_of(m.group(1))}
    for side in ("long", "short"):
        sm = _SIDE.fullmatch(kv.get(side, ""))
        out[side] = {"open": int(sm.group(1)), "pending": int(sm.group(2)), "c": int(sm.group(3))} if sm else None
    for k in ("realized", "balance", "equity", "margin_free"):
        try:
            out[k] = float(kv[k])
        except (KeyError, ValueError):
            out[k] = None
    out["ticks"] = int(kv["ticks"]) if kv.get("ticks", "").isdigit() else None
    return out


def scan_alerts(path: str) -> dict:
    """The last heartbeat, the last start, the last few non-heartbeat lines of one alerts.log (a 64 KB tail)."""
    lines = tail_lines(path)
    hb, up, events = None, None, []
    for ln in lines:
        if "heartbeat:" in ln:
            p = parse_heartbeat(ln)
            if p:
                hb = p
            continue
        events.append(ln)
        if "live driver up" in ln:
            up = ln[:19]
    return {"hb": hb, "last_up": up, "events": events[-6:]}


def scan_processes() -> dict:
    """{normalised config path: (pid, create_time)} of the running live_bot_demo.py processes."""
    if CTX.scan is not None:
        return CTX.scan()
    import psutil
    out = {}
    for p in psutil.process_iter(["pid", "cmdline", "create_time"]):
        cl = " ".join(p.info.get("cmdline") or [])
        if "live_bot_demo.py" not in cl:
            continue
        m = re.search(r"--config\s+\"?([^\"]+?\.json)", cl)
        if m:
            out[norm(m.group(1))] = (p.info["pid"], p.info.get("create_time") or 0.0)
    return out


def process_alive(needle: str) -> int | None:
    """pid of a process whose command line holds `needle` (python or pythonw), else None."""
    import psutil
    for p in psutil.process_iter(["pid", "cmdline"]):
        if needle in " ".join(p.info.get("cmdline") or []):
            return p.info["pid"]
    return None


# ------------------------------------------------------------------------------------------------ manifest and bots
def load_manifest() -> dict:
    m = read_json(CTX.manifest)
    if isinstance(m, list):
        m = {"bots": m}
    return m


def broker_of(cfg: dict) -> str:
    login = int(cfg.get("login") or 0)
    for key, prof in FC.BROKERS.items():
        if int(prof["login"]) == login:
            return key
    path = str(cfg.get("terminal_path") or "").lower()
    return "alfa" if "alfa" in path else ("robo" if "mt5live" in path else "?")


def base_symbol_of(cfg: dict) -> str:
    sym = str((cfg.get("card") or {}).get("symbol") or "").upper()
    if sym:
        return sym
    sym = str(cfg.get("symbol") or "").upper()
    suffix = FC.BROKERS.get(broker_of(cfg), {}).get("suffix", "")
    return sym[: -len(suffix)] if suffix and sym.endswith(suffix.upper()) else sym


def flag_info(state_dir: str, paused: set, name: str) -> dict:
    fp = os.path.join(state_dir or "", "stop.flag")
    if not state_dir or not os.path.exists(fp):
        return {"exists": False, "ours": False, "recorded": name in paused}
    try:
        ours = bool(LP._is_ours(fp))
    except Exception:                                               # noqa: BLE001
        ours = False
    return {"exists": True, "ours": ours, "recorded": name in paused}


def classify(enabled: bool, pid, hb_age, flag: dict, fatal, young: bool) -> str:
    if pid:
        if young and (hb_age is None or hb_age > STALE_SEC):
            return "starting"
        if hb_age is None or hb_age > STALE_SEC:
            return "stale"
        return "running"
    if not enabled:
        return "disabled"                        # a retired bot keeps its old FATAL and flag in the log: not news
    if flag["exists"]:
        return "stopped"
    if fatal:
        return "fatal"
    return "down"


def bot_view(entry: dict, procs: dict, paused: set, now: float) -> dict:
    name = entry.get("name", "?")
    enabled = bool(entry.get("enabled", True))
    out = {"name": name, "enabled": enabled, "config": entry.get("config", ""), "note": entry.get("note") or entry.get("retired_note") or ""}
    try:
        cfg = read_json(entry["config"])
    except (OSError, ValueError, KeyError) as e:
        out.update({"status": "error", "error": "конфиг не читается: %s" % e, "demo": False})
        return out
    login = int(cfg.get("login") or 0)
    state_dir = cfg.get("state_dir", "")
    alerts = os.path.join(state_dir, "alerts.log")
    scan = scan_alerts(alerts) if os.path.exists(alerts) else {"hb": None, "last_up": None, "events": []}
    pid, ctime = procs.get(norm(entry.get("config")), (None, 0.0))
    hb = scan["hb"]
    hb_age = (now - hb["epoch"]) if hb and hb.get("epoch") else None
    try:
        fatal = LW.fatal_ended(alerts) if os.path.exists(alerts) else None
    except Exception:                                               # noqa: BLE001
        fatal = None
    flag = flag_info(state_dir, paused, name)
    young = bool(pid and ctime and now - ctime < FRESH_SEC)
    sb, ss = cfg.get("settings_buy") or {}, cfg.get("settings_sell") or {}
    card = cfg.get("card") or {}
    longs, shorts = (hb or {}).get("long"), (hb or {}).get("short")
    if hb and not pid and (hb_age is None or hb_age > HB_SHOW_S):
        longs = shorts = hb = hb_age = None        # a retired bot's heartbeat from September is not the book of today
    out.update({
        "symbol": cfg.get("symbol"), "base_symbol": base_symbol_of(cfg), "broker": broker_of(cfg), "login": login,
        "demo": login in LP.DEMO_LOGINS, "magic": cfg.get("magic"), "pid": pid, "state_dir": state_dir,
        "status": classify(enabled, pid, hb_age, flag, fatal, young), "hb": hb, "hb_age_s": hb_age,
        "open_long": longs["open"] if longs else None, "open_short": shorts["open"] if shorts else None,
        "pending": ((longs or {}).get("pending", 0) + (shorts or {}).get("pending", 0)) if hb else None,
        "card_run": card.get("run_id"), "card_path": card.get("path"),
        "lots_buy": sb.get("lots"), "lots_sell": ss.get("lots"), "max_grid_lot": cfg.get("max_grid_lot"),
        "flag": flag, "fatal": fatal, "last_up": scan["last_up"], "events": scan["events"],
        "started": now_str(ctime) if ctime else None,
    })
    return out


def accounts_view(bots: list) -> list:
    """The balance/equity in a heartbeat belong to the ACCOUNT, every bot of a broker repeats them: one row per broker,
    from the freshest heartbeat."""
    acc = {}
    for b in bots:
        hb = b.get("hb")
        if not hb or b.get("broker") in (None, "?"):
            continue
        a = acc.setdefault(b["broker"], {"broker": b["broker"], "login": b.get("login"), "bots": 0, "open": 0, "ts": ""})
        a["bots"] += 1
        a["open"] += (b.get("open_long") or 0) + (b.get("open_short") or 0)
        if hb["ts"] >= a["ts"] and hb.get("balance") is not None:
            a.update({"ts": hb["ts"], "balance": hb["balance"], "equity": hb["equity"], "margin_free": hb["margin_free"]})
    for a in acc.values():
        if a.get("balance") is not None and a.get("equity") is not None:
            a["floating"] = round(a["equity"] - a["balance"], 2)
    return sorted(acc.values(), key=lambda a: a["broker"])


def gateways_view(manifest: dict) -> list:
    out = []
    try:
        gst = (LW.load_state().get("_gateway") or {})
    except Exception:                                               # noqa: BLE001
        gst = {}
    for tp in LW.gateway_paths(manifest):
        try:
            pids = LW.terminal_pids(tp)
        except Exception:                                           # noqa: BLE001
            pids = []
        seen = (gst.get(tp) or {}).get("alive_at")
        out.append({"path": tp, "label": "alfa" if "alfa" in tp.lower() else ("robo" if "mt5live" in tp.lower() else os.path.basename(os.path.dirname(tp))),
                    "pids": list(pids), "alive": bool(pids), "stop_flag": os.path.exists(os.path.join(os.path.dirname(tp), LW.TERMINAL_STOP_FLAG)),
                    "seen_min": round((CTX.clock() - seen) / 60.0, 1) if seen else None})
    return out


def recovery_view() -> dict:
    try:
        st = os.stat(CTX.recovery_lock)
        with io.open(CTX.recovery_lock, encoding="utf-8-sig") as f:
            holder = f.read().strip()
        return {"locked": True, "holder": holder, "age_min": round((CTX.clock() - st.st_mtime) / 60.0, 1)}
    except OSError:
        return {"locked": False}


def pause_view() -> dict | None:
    try:
        rec = LP._read_record(CTX.record)
    except Exception:                                               # noqa: BLE001
        return None
    paused = list(rec.get("paused") or [])
    if not paused:
        return None
    try:
        age = LP.record_age_s(rec)
    except Exception:                                               # noqa: BLE001
        age = None
    return {"paused": paused, "age_min": round(age / 60.0, 1) if age is not None else None}


def overview() -> dict:
    now = CTX.clock()
    manifest = load_manifest()
    pv = pause_view()
    paused = set((pv or {}).get("paused") or [])
    procs = scan_processes()
    bots = [bot_view(e, procs, paused, now) for e in manifest.get("bots", []) if isinstance(e, dict)]
    counts = {}
    for b in bots:
        counts[b["status"]] = counts.get(b["status"], 0) + 1
    wd = None
    try:
        wd = process_alive("live_watchdog.py")
    except Exception:                                               # noqa: BLE001
        pass
    return {
        "now": now_str(now), "epoch": now, "manifest": CTX.manifest,
        "watchdog": {"alive": bool(wd), "pid": wd}, "gateways": gateways_view(manifest),
        "accounts": accounts_view(bots), "pause": pv, "recovery": recovery_view(), "bots": bots, "counts": counts,
        "jobs": jobs_view(), "busy": bool(active_job()),
    }


# ------------------------------------------------------------------------------------------------ jobs
class Job:
    def __init__(self, kind: str, names: list, title: str):
        self.id = time.strftime("%Y%m%d_%H%M%S") + "_%03d" % (int(time.time() * 1000) % 1000)
        self.kind, self.names, self.title = kind, list(names), title
        self.state, self.rc, self.started, self.finished = "running", None, CTX.clock(), None
        os.makedirs(CTX.jobs_dir, exist_ok=True)
        self.log_path = os.path.join(CTX.jobs_dir, "job_%s.log" % self.id)

    def say(self, text: str) -> None:
        with io.open(self.log_path, "a", encoding="utf-8") as f:
            f.write("%s  %s\n" % (now_str(), text))

    def view(self) -> dict:
        end = self.finished or CTX.clock()
        return {"id": self.id, "kind": self.kind, "names": self.names, "title": self.title, "state": self.state, "rc": self.rc,
                "started": now_str(self.started), "elapsed_s": round(end - self.started, 1)}


_JOBS: list = []
_LOCK = threading.Lock()


def active_job() -> Job | None:
    for j in _JOBS:
        if j.state == "running":
            return j
    return None


def jobs_view() -> list:
    return [j.view() for j in reversed(_JOBS[-8:])]


def run_step(argv: list, job: Job) -> int:
    """One subprocess of a job, its output appended to the job log (a test replaces this through CTX.run_step)."""
    job.say("$ " + " ".join(argv))
    if CTX.run_step is not None:
        return int(CTX.run_step(argv, job))
    with io.open(job.log_path, "a", encoding="utf-8") as lf:
        p = subprocess.Popen(argv, cwd=CTX.root, stdout=lf, stderr=subprocess.STDOUT, creationflags=NO_WINDOW)
        return p.wait()


def pause_cmd(names: list, timeout: int = 600) -> list:
    return [CTX.python, "-X", "utf8", os.path.join("scripts", "live_pause.py"), "--pause", "--only", ",".join(names), "--timeout", str(timeout)]


def resume_cmd(names: list) -> list:
    return [CTX.python, "-X", "utf8", os.path.join("scripts", "live_pause.py"), "--resume", "--only", ",".join(names)]


def recovery_cmd(only: str = "", ack_fatal: bool = False) -> list:
    cmd = ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", CTX.recovery_ps1, "-Manifest", CTX.manifest]
    if only:
        cmd += ["-Only", only]
        if ack_fatal:
            cmd += ["-AckFatal"]
    return cmd


def launch(kind: str, names: list, title: str, work) -> Job:
    """Run work(job) in a thread; ONE mutating job at a time (two stops/starts racing each other is how a bot is raised twice)."""
    with _LOCK:
        cur = active_job()
        if cur:
            raise Refusal("уже идёт операция '%s' (%s) - дождитесь конца" % (cur.title, cur.id))
        job = Job(kind, names, title)
        _JOBS.append(job)
        del _JOBS[:-30]

    def body():
        try:
            rc = work(job)
            job.rc = rc
            job.state = "done" if not rc else "failed"
        except Refusal as e:
            job.say("ОТКАЗ: %s" % e)
            job.state, job.rc = "failed", 2
        except SystemExit as e:                                     # the project's tools refuse through SystemExit
            job.say("ОТКАЗ инструмента: %s" % e)
            job.state, job.rc = "failed", 2
        except Exception as e:                                      # noqa: BLE001
            job.say("ОШИБКА: %s: %s" % (type(e).__name__, e))
            job.state, job.rc = "failed", 1
        finally:
            job.finished = CTX.clock()
            job.say("итог: %s (код %s)" % (job.state, job.rc))

    threading.Thread(target=body, daemon=True, name="live-job-" + job.id).start()
    return job


def run_steps(steps: list):
    def work(job: Job) -> int:
        for argv in steps:
            rc = run_step(argv, job)
            if rc:
                job.say("шаг завершился кодом %s - дальше не иду" % rc)
                return rc
        return 0
    return work


# ------------------------------------------------------------------------------------------------ actions
def entries_by_name(names: list) -> list:
    man = load_manifest()
    have = {e.get("name"): e for e in man.get("bots", []) if isinstance(e, dict)}
    missing = [n for n in names if n not in have]
    if missing:
        raise Refusal("в манифесте нет ботов: %s" % ", ".join(missing))
    return [have[n] for n in names]


def guard_demo(entries: list) -> None:
    for e in entries:
        try:
            login = int(read_json(e["config"]).get("login") or 0)
        except (OSError, ValueError, KeyError) as exc:
            raise Refusal("конфиг бота %s не читается: %s" % (e.get("name"), exc))
        if login not in LP.DEMO_LOGINS:
            raise Refusal("бот %s на логине %s - не демо; окно его не трогает" % (e.get("name"), login))


def views_of(names: list) -> dict:
    now = CTX.clock()
    pv = pause_view()
    paused = set((pv or {}).get("paused") or [])
    procs = scan_processes()
    return {e["name"]: bot_view(e, procs, paused, now) for e in entries_by_name(names)}


#: how long a start waits for the processes to show up after live_recovery.ps1 returned (it already waited for each driver)
START_WAIT_S = 150.0
START_WAIT_ALL_S = 90.0
POLL_S = 5.0


def wait_up(job: Job, names: list, timeout_s: float) -> list:
    """The names (of `names`) whose bot process is still not alive after `timeout_s`."""
    cfg_of = {e.get("name"): norm(e.get("config")) for e in load_manifest().get("bots", []) if isinstance(e, dict)}
    t0 = time.monotonic()
    missing = list(names)
    while True:
        procs = scan_processes()
        missing = [n for n in names if cfg_of.get(n) not in procs]
        if not missing or time.monotonic() - t0 >= timeout_s:
            return missing
        time.sleep(POLL_S)


def act_start(names: list, all_bots: bool, ack_fatal: bool, force_flag: bool) -> Job:
    man = load_manifest()
    enabled = [e["name"] for e in man.get("bots", []) if isinstance(e, dict) and e.get("enabled", True)]
    target = enabled if all_bots else list(names)
    if not target:
        raise Refusal("не выбрано ни одного бота")
    entries = entries_by_name(target)
    guard_demo(entries)
    vs = views_of(target)
    steps, notes = [], []
    to_resume = [n for n in target if vs[n]["status"] == "stopped" and vs[n]["flag"]["exists"] and (vs[n]["flag"]["ours"] or vs[n]["flag"]["recorded"])]
    foreign = [n for n in target if vs[n]["status"] == "stopped" and n not in to_resume]
    if foreign and not force_flag and not all_bots:
        raise Refusal("у %s стоит чужой stop.flag (поставлен не окном и не live_pause): снимите его вручную или повторите с 'снять чужой флаг'" % ", ".join(foreign))
    fatals = [n for n in target if vs[n]["status"] == "fatal"]
    if fatals and not ack_fatal and not all_bots:
        raise Refusal("%s: последний запуск кончился FATAL (%s) - нужен разбор; запуск только с подтверждением 'FATAL разобран'" % (", ".join(fatals), (vs[fatals[0]]["fatal"] or "")[:160]))
    if all_bots:
        if to_resume:
            steps.append(resume_cmd(to_resume))
        steps.append(recovery_cmd())
        notes.append("все включённые: возобновить %d, затем live_recovery.ps1 (поднимет остальных упавших, FATAL пропустит)" % len(to_resume))
    else:
        if to_resume:
            steps.append(resume_cmd(to_resume))
        for n in target:
            st = vs[n]["status"]
            if st in ("running", "starting", "stale") or n in to_resume:
                continue
            if st == "stopped" and force_flag:
                fp = os.path.join(vs[n]["state_dir"], "stop.flag")
                steps.append(["__rm__", fp])
            steps.append(recovery_cmd(only=n, ack_fatal=(st == "fatal" and ack_fatal)))
    if not steps:
        raise Refusal("нечего запускать: все выбранные уже работают")

    def work(job: Job) -> int:
        for s in steps:
            if s and s[0] == "__rm__":
                try:
                    os.remove(s[1])
                    job.say("снят чужой stop.flag: %s" % s[1])
                except OSError as e:
                    raise Refusal("флаг не снят: %s" % e)
                continue
            rc = run_step(s, job)
            if rc:
                job.say("шаг завершился кодом %s - дальше не иду" % rc)
                return rc
        expect = [n for n in target if vs[n]["status"] != "fatal" and not (all_bots and vs[n]["status"] == "stopped" and n not in to_resume)]
        missing = wait_up(job, expect, START_WAIT_ALL_S if all_bots else START_WAIT_S)
        if missing and not all_bots:
            job.say("не поднялись: %s - причина в stderr.log бота и в logs/live_recovery.log" % ", ".join(missing))
            return 4
        if missing:
            job.say("не подняты: %s (FATAL и намеренные остановки пропускаются; остальное - в logs/live_recovery.log)" % ", ".join(missing))
        else:
            job.say("все ожидаемые боты работают")
        return 0
    return launch("start", target, "Запуск: %s" % ("все включённые" if all_bots else ", ".join(target)), work)


def act_stop(names: list, all_bots: bool) -> Job:
    man = load_manifest()
    enabled = [e["name"] for e in man.get("bots", []) if isinstance(e, dict) and e.get("enabled", True)]
    target = enabled if all_bots else list(names)
    if not target:
        raise Refusal("не выбрано ни одного бота")
    guard_demo(entries_by_name(target))
    not_enabled = [n for n in target if n not in enabled]
    if not_enabled:
        raise Refusal("%s выключены в манифесте: остановка (live_pause) работает только по включённым" % ", ".join(not_enabled))
    return launch("stop", target, "Остановка: %s" % ("все включённые" if all_bots else ", ".join(target)), run_steps([pause_cmd(target)]))


def act_restart(name: str) -> Job:
    guard_demo(entries_by_name([name]))
    return launch("restart", [name], "Перезапуск: %s" % name, run_steps([pause_cmd([name]), resume_cmd([name])]))


def act_enable(name: str, enabled: bool) -> dict:
    (entry,) = entries_by_name([name])
    guard_demo([entry])
    vs = views_of([name])[name]
    if not enabled and vs["status"] in ("running", "starting", "stale"):
        raise Refusal("%s работает: сначала остановите, потом выключайте в манифесте" % name)
    man = load_manifest()
    for e in man["bots"]:
        if isinstance(e, dict) and e.get("name") == name:
            if bool(e.get("enabled", True)) == enabled:
                return {"ok": True, "message": "без изменений"}
            e["enabled"] = enabled
    bak = "%s.bak_%s" % (CTX.manifest, time.strftime("%Y%m%d_%H%M%S"))
    shutil.copy2(CTX.manifest, bak)
    write_json_atomic(CTX.manifest, man)
    return {"ok": True, "message": "%s: enabled=%s (копия манифеста: %s)" % (name, enabled, bak)}


# ------------------------------------------------------------------------------------------------ details, logs, fills
KINDS = {"alerts": "alerts.log", "stdout": "stdout.log", "stderr": "stderr.log"}


def read_log(name: str, kind: str, n: int) -> dict:
    (entry,) = entries_by_name([name])
    cfg = read_json(entry["config"])
    fn = KINDS.get(kind)
    if not fn:
        raise Refusal("неизвестный журнал %r" % kind)
    path = os.path.join(cfg.get("state_dir", ""), fn)
    lines = tail_lines(path, 512 * 1024)[-max(1, min(int(n), 2000)):]
    return {"path": path, "exists": os.path.exists(path), "lines": lines}


def read_fills(broker: str, bot_name: str, limit: int = 20) -> list:
    path = os.path.join(CTX.fills_dir, broker, "fills.jsonl")
    out = []
    for ln in tail_lines(path, 384 * 1024)[::-1]:
        try:
            d = json.loads(ln)
        except ValueError:
            continue
        if d.get("bot") == bot_name:
            out.append(d)
            if len(out) >= limit:
                break
    return out


def bot_detail(name: str) -> dict:
    (entry,) = entries_by_name([name])
    v = views_of([name])[name]
    cfg = read_json(entry["config"])
    return {"view": v, "settings_buy": cfg.get("settings_buy") or {}, "settings_sell": cfg.get("settings_sell") or {},
            "expected_spec": cfg.get("expected_spec") or {}, "comment": cfg.get("comment"), "card": cfg.get("card"),
            "fills": read_fills(v.get("broker", ""), name), "alerts": read_log(name, "alerts", 12)["lines"],
            "events": [ln for ln in tail_lines(os.path.join(v.get("state_dir", ""), "alerts.log"), 384 * 1024) if "heartbeat:" not in ln][-40:]}


# ------------------------------------------------------------------------------------------------ sets
_CH_CACHE = {"mtime": None, "data": []}


def champions() -> list:
    try:
        mt = os.path.getmtime(CTX.champions)
    except OSError:
        return []
    if _CH_CACHE["mtime"] != mt:
        _CH_CACHE.update({"mtime": mt, "data": read_json(CTX.champions)})
    return _CH_CACHE["data"]


def resolve_card(ref: str) -> str | None:
    """A card path (repo-relative or absolute, with or without .gz) -> an existing file, else None."""
    if not ref:
        return None
    p = ref if os.path.isabs(ref) else os.path.join(CTX.root, ref)
    for cand in (p, p + ".gz", p[:-3] if p.endswith(".gz") else p):
        if os.path.isfile(cand):
            return cand
    return None


def candidates(name: str) -> dict:
    (entry,) = entries_by_name([name])
    cfg = read_json(entry["config"])
    base = base_symbol_of(cfg)
    cur = (cfg.get("card") or {})
    cands, seen = [], set()

    def add(item: dict) -> None:
        key = item.get("run_id") or item.get("path")
        if key in seen:
            for c in cands:
                if (c.get("run_id") or c.get("path")) == key:
                    c["tags"] = sorted(set(c.get("tags", [])) | set(item.get("tags", [])))
            return
        seen.add(key)
        item["exists"] = bool(resolve_card(item.get("path", "")))
        cands.append(item)

    for ch in champions():
        if str(ch.get("symbol", "")).upper() != base:
            continue
        for t in ch.get("top") or []:
            tags = ["чемпион #%s" % t.get("rank")]
            if str(t.get("rank")) == "1" and (ch.get("realmoney") or {}).get("passport"):
                tags.append("паспорт")
            add({"run_id": str(t.get("run_id", ""))[:8], "path": str(t.get("source", "")).replace("\\", "/"), "score": t.get("score"),
                 "liquidation": t.get("liquidation"), "floor": t.get("floor"), "trades": t.get("trades"), "tags": tags})
    try:
        for e in load_manifest().get("bots", []):
            if not isinstance(e, dict):
                continue
            try:
                c2 = read_json(e["config"])
            except (OSError, ValueError, KeyError):
                continue
            card = c2.get("card") or {}
            if base_symbol_of(c2) == base and card.get("path"):
                add({"run_id": card.get("run_id"), "path": str(card["path"]).replace("\\", "/"), "tags": ["у бота %s" % e.get("name")]})
    except (OSError, ValueError):
        pass
    for c in cands:
        c["current"] = bool(cur.get("run_id") and c.get("run_id") == cur.get("run_id"))
    cands.sort(key=lambda c: (not c["current"], -(float(c["score"]) if c.get("score") not in (None, "") else -1e9)))
    return {"bot": name, "base_symbol": base, "broker": broker_of(cfg), "current": cur, "candidates": cands}


def flatten(d: dict, prefix: str = "") -> dict:
    out = {}
    for k, v in (d or {}).items():
        if isinstance(v, dict):
            out.update(flatten(v, prefix + k + "."))
        else:
            out[prefix + k] = v
    return out


def diff_config(old: dict, new: dict) -> list:
    """Field-by-field difference of the part of a live config a SET decides (settings, lot cap, card, spec)."""
    keys = ("settings", "settings_buy", "settings_sell", "max_grid_lot", "card", "expected_spec")
    a = flatten({k: old.get(k) for k in keys})
    b = flatten({k: new.get(k) for k in keys})
    rows = []
    for k in sorted(set(a) | set(b)):
        if a.get(k) != b.get(k):
            rows.append({"field": k, "old": a.get(k), "new": b.get(k)})
    return rows


#: per-side settings that are the OPERATOR'S state, not a property of a set: open_first_order=false is the soft withdrawal of
#: T-473 (the bot only closes its basket). A card carries its own True and a set change must not switch that back on silently.
SWITCHES = ("open_positions", "open_first_order")


def build_candidate(name: str, card_ref: str, keep_lots: bool, probe: bool, keep_switches: bool = True) -> dict:
    """The new config of bot `name` from a card: the project's converter, the bot's own broker profile slot, magic and state."""
    (entry,) = entries_by_name([name])
    guard_demo([entry])
    old = read_json(entry["config"])
    card_path = resolve_card(card_ref)
    if not card_path:
        raise Refusal("карточка не найдена: %s" % card_ref)
    broker = broker_of(old)
    if broker not in FC.BROKERS or FC.BROKERS[broker].get("real"):
        raise Refusal("брокер бота (%s) не демо-профиль конструктора" % broker)
    base = base_symbol_of(old)
    lots = 0.0
    if keep_lots:
        try:
            lots = float((old.get("settings_buy") or {}).get("lots") or 0.0)
        except (TypeError, ValueError):
            lots = 0.0
    try:
        new, notes = FC.build(card_path, broker, base, int(old["magic"]), state_dir=old.get("state_dir", ""), probe=probe, lots=lots)
    except SystemExit as e:
        raise Refusal(str(e))
    if str(new.get("symbol", "")).upper() != str(old.get("symbol", "")).upper():
        raise Refusal("символ нового конфига %s не совпадает с символом бота %s" % (new.get("symbol"), old.get("symbol")))
    if int(new["magic"]) != int(old["magic"]):
        raise Refusal("magic обязан остаться прежним")
    if keep_switches:
        for side in ("settings_buy", "settings_sell"):
            for key in SWITCHES:
                if key in (old.get(side) or {}) and key in (new.get(side) or {}) and old[side][key] != new[side][key]:
                    notes.append("сохранён переключатель %s.%s=%r (у карточки %r): это состояние оператора, не свойство сета" % (side, key, old[side][key], new[side][key]))
                    new[side][key] = old[side][key]
    for k in ("login", "server", "terminal_path"):
        if old.get(k) != new.get(k):
            raise Refusal("профиль брокера в новом конфиге другой (%s: %r -> %r)" % (k, old.get(k), new.get(k)))
    return {"old": old, "new": new, "notes": notes, "card_path": card_path, "entry": entry}


def preview_set(name: str, card_ref: str, keep_lots: bool, probe: bool, keep_switches: bool = True) -> dict:
    b = build_candidate(name, card_ref, keep_lots, probe, keep_switches)
    rows = diff_config(b["old"], b["new"])
    cur = (b["old"].get("card") or {}).get("run_id")
    notes = list(b["notes"])
    if not probe:
        notes.append("expected_spec не сверен с терминалом (проба делается при применении, если отмечена)")
    return {"ok": True, "bot": name, "same_card": bool(cur and cur == (b["new"].get("card") or {}).get("run_id")), "n_changed": len(rows),
            "diff": rows, "notes": notes, "card": b["new"].get("card"), "max_grid_lot": b["new"].get("max_grid_lot")}


def check_swap(name: str, card_ref: str, keep_lots: bool, keep_switches: bool = True) -> dict:
    """live_swap.py - the dry adoption of the bot's CURRENT book by the new config; a refusal (rc 1) is a reason."""
    b = build_candidate(name, card_ref, keep_lots, probe=False, keep_switches=keep_switches)
    os.makedirs(CTX.jobs_dir, exist_ok=True)
    cand = os.path.join(CTX.jobs_dir, "cand_%s_%s.json" % (name, (b["new"].get("card") or {}).get("run_id")))
    write_json_atomic(cand, b["new"])
    try:
        res = subprocess.run([CTX.python, "-X", "utf8", os.path.join("scripts", "live_swap.py"), "--old", b["entry"]["config"], "--new", cand],
                             cwd=CTX.root, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=150, creationflags=NO_WINDOW)
    except subprocess.TimeoutExpired:
        return {"ok": False, "rc": None, "report": "проверка принятия не уложилась в 150 с"}
    return {"ok": res.returncode == 0, "rc": res.returncode, "report": (res.stdout or "") + (res.stderr or ""), "candidate": cand}


def wait_first_heartbeat(job: Job, alerts: str, since: float, timeout_s: float, expect_open: int | None, poll_s: float | None = None) -> tuple:
    """(ok, text): 'live driver up' and one heartbeat stamped after `since`; the open count must match what the old book held."""
    t0 = time.monotonic()
    up = None
    while time.monotonic() - t0 < timeout_s:
        for ln in tail_lines(alerts, 32768):
            ts = epoch_of(ln[:19])
            if ts is None or ts < since - 2:
                continue
            if "[FATAL]" in ln and "another instance holds" not in ln:
                return False, "FATAL после старта: %s" % ln[:200]
            if "live driver up" in ln:
                up = ln
            hb = parse_heartbeat(ln)
            if up and hb:
                opens = (hb["long"]["open"] if hb.get("long") else 0) + (hb["short"]["open"] if hb.get("short") else 0)
                if expect_open and opens == 0:
                    return False, "после старта открыто 0, до замены было %d - принятия позиций не произошло" % expect_open
                tail = "" if expect_open in (None, opens) else " (до замены было %d: за время замены мог сработать тейк)" % expect_open
                return True, "поднялся: %s; первое сердцебиение: открыто %d%s" % (up[:120], opens, tail)
        time.sleep(POLL_S if poll_s is None else poll_s)
    return False, "за %.0f с нет 'live driver up' и сердцебиения" % timeout_s


def apply_set(name: str, card_ref: str, keep_lots: bool, probe: bool, restart: bool, dry: bool, keep_switches: bool = True) -> Job:
    """Write the new set and (when `restart`) swap it in the way T-473 prescribes. Everything before the stop is read-only."""
    b = build_candidate(name, card_ref, keep_lots, probe, keep_switches)
    v = views_of([name])[name]
    entry, old, new = b["entry"], b["old"], b["new"]
    cfg_path = entry["config"]
    running = v["status"] in ("running", "starting", "stale")
    n_open = (v.get("open_long") or 0) + (v.get("open_short") or 0)
    if (new.get("card") or {}).get("run_id") == (old.get("card") or {}).get("run_id") and not diff_config(old, new):
        raise Refusal("у бота уже этот сет, различий нет")
    if v["status"] == "fatal":
        raise Refusal("бот в состоянии FATAL: сначала разбор и запуск, потом замена сета")
    if v["flag"]["exists"] and not (v["flag"]["ours"] or v["flag"]["recorded"]):
        raise Refusal("у бота чужой stop.flag (поставлен не окном и не live_pause): замена сета с ним не работает, снимите флаг сами")
    cand_dir = os.path.join(CTX.live_dir, "candidates")
    cand = os.path.join(cand_dir, "%s_%s.json" % (name, (new.get("card") or {}).get("run_id")))

    def work(job: Job) -> int:
        os.makedirs(cand_dir, exist_ok=True)
        write_json_atomic(cand, new)
        job.say("кандидат записан: %s" % cand)
        for n in b["notes"]:
            job.say("конструктор: %s" % n)
        if dry or not restart:
            job.say("конфиг бота НЕ тронут (%s); применить: повторить без 'только подготовить' и с перезапуском" % ("режим 'только подготовить'" if dry else "перезапуск не отмечен"))
            return 0
        if n_open and running:
            job.say("у бота открыто %d: проверка принятия (live_swap)" % n_open)
            sw = check_swap(name, card_ref, keep_lots, keep_switches)
            job.say(sw["report"][-1800:])
            if not sw["ok"]:
                raise Refusal("проверка принятия не прошла - замена не начата, бот не тронут")
        ts = time.strftime("%Y%m%d_%H%M%S")
        bak = "%s.bak_%s" % (cfg_path, ts)
        shutil.copy2(cfg_path, bak)
        job.say("копия старого конфига: %s" % bak)
        sd = old.get("state_dir", "")
        sweep = os.path.join(CTX.root, "scripts", "t155_slippage.py")
        if os.path.exists(sweep):
            rc = run_step([CTX.python, "-X", "utf8", sweep, "--sweep", "--quiet", "--manifest", CTX.manifest], job)
            job.say("сбор исполнений перед заменой: код %s (не критично)" % rc)
        if not v["flag"]["exists"]:                    # running OR down without a flag: the flag is the watchdog's barrier
            rc = run_step(pause_cmd([name]), job)
            if rc:
                raise Refusal("остановка не удалась (код %s) - ничего не менял" % rc)
        sw_dir = "%s.swap_%s" % (sd, ts)
        moved = False
        try:
            if sd and os.path.isdir(sd):
                os.rename(sd, sw_dir)
                moved = True
                job.say("старая папка состояния отложена: %s" % sw_dir)
            os.makedirs(sd, exist_ok=True)
            write_json_atomic(cfg_path, new)
            job.say("новый конфиг записан: %s (карточка %s)" % (cfg_path, (new.get("card") or {}).get("run_id")))
            since = CTX.clock()
            rc = run_step(resume_cmd([name]), job)
            if rc:
                raise RuntimeError("возобновление кончилось кодом %s" % rc)
            ok, text = wait_first_heartbeat(job, os.path.join(sd, "alerts.log"), since, 240.0, n_open if n_open else None)
            job.say(text)
            if not ok:
                raise RuntimeError(text)
            return 0
        except (OSError, RuntimeError, Refusal) as e:
            job.say("СБОЙ замены: %s - ОТКАТ" % e)
            run_step(pause_cmd([name]), job)
            if os.path.isdir(sd):
                try:
                    os.rename(sd, "%s.failed_%s" % (sd, ts))
                except OSError as oe:
                    job.say("новую папку состояния не убрать: %s" % oe)
            if moved and os.path.isdir(sw_dir) and not os.path.isdir(sd):
                os.rename(sw_dir, sd)
            shutil.copy2(bak, cfg_path)
            job.say("старый конфиг и папка состояния возвращены; запускаю старого бота")
            run_step(resume_cmd([name]), job)
            return 3
    return launch("set", [name], "Сет %s -> карточка %s%s" % (name, (new.get("card") or {}).get("run_id"), " (только подготовить)" if dry or not restart else ""), work)


# ------------------------------------------------------------------------------------------------ HTTP
def _guard():
    host = (request.host or "").split(":")[0]
    if host not in CTX.allowed_hosts:
        return jsonify({"ok": False, "error": "чужое имя сервера"}), 403
    if request.method == "POST":
        if request.headers.get(HEADER) != "1":
            return jsonify({"ok": False, "error": "нет заголовка %s" % HEADER}), 403
        body = request.get_json(silent=True) or {}
        if body.get("confirm") is not True:
            return jsonify({"ok": False, "error": "нужно confirm=true: действие подтверждает оператор"}), 400
    return None


bp.before_request(_guard)


def _ok(**kw):
    kw.setdefault("ok", True)
    return jsonify(kw)


def _refuse(e: Exception, code: int = 409):
    return jsonify({"ok": False, "refusal": str(e)}), code


def _body() -> dict:
    return request.get_json(silent=True) or {}


@bp.get("/api/live/overview")
def api_overview():
    try:
        return jsonify(overview())
    except Exception as e:                                          # noqa: BLE001
        return jsonify({"ok": False, "error": "%s: %s" % (type(e).__name__, e)}), 500


@bp.get("/api/live/bot/<name>")
def api_bot(name):
    try:
        return jsonify(bot_detail(name))
    except Refusal as e:
        return _refuse(e, 404)


@bp.get("/api/live/log/<name>")
def api_log(name):
    try:
        return jsonify(read_log(name, request.args.get("kind", "alerts"), int(request.args.get("n", "300"))))
    except Refusal as e:
        return _refuse(e, 404)


@bp.get("/api/live/jobs/<jid>")
def api_job(jid):
    for j in _JOBS:
        if j.id == jid:
            return jsonify({"job": j.view(), "log": tail_lines(j.log_path, 128 * 1024)[-400:]})
    return jsonify({"ok": False, "error": "нет такой операции"}), 404


@bp.get("/api/live/sets/<name>")
def api_sets(name):
    try:
        return jsonify(candidates(name))
    except Refusal as e:
        return _refuse(e, 404)


def _action(fn):
    try:
        r = fn()
        return _ok(job=r.view()) if isinstance(r, Job) else jsonify(r)
    except Refusal as e:
        return _refuse(e)
    except SystemExit as e:
        return _refuse(e)


@bp.post("/api/live/start")
def api_start():
    b = _body()
    return _action(lambda: act_start(b.get("names") or [], bool(b.get("all")), bool(b.get("ack_fatal")), bool(b.get("force_flag"))))


@bp.post("/api/live/stop")
def api_stop():
    b = _body()
    return _action(lambda: act_stop(b.get("names") or [], bool(b.get("all"))))


@bp.post("/api/live/restart")
def api_restart():
    return _action(lambda: act_restart(str(_body().get("name") or "")))


@bp.post("/api/live/enable")
def api_enable():
    b = _body()
    return _action(lambda: act_enable(str(b.get("name") or ""), bool(b.get("enabled"))))


@bp.post("/api/live/sets/preview")
def api_preview():
    b = _body()
    return _action(lambda: preview_set(str(b.get("bot") or ""), str(b.get("card") or ""), bool(b.get("keep_lots", True)), bool(b.get("probe")), bool(b.get("keep_switches", True))))


@bp.post("/api/live/sets/check")
def api_check():
    b = _body()
    return _action(lambda: check_swap(str(b.get("bot") or ""), str(b.get("card") or ""), bool(b.get("keep_lots", True)), bool(b.get("keep_switches", True))))


@bp.post("/api/live/sets/apply")
def api_apply():
    b = _body()
    return _action(lambda: apply_set(str(b.get("bot") or ""), str(b.get("card") or ""), bool(b.get("keep_lots", True)), bool(b.get("probe")),
                                     bool(b.get("restart")), bool(b.get("dry")), bool(b.get("keep_switches", True))))
