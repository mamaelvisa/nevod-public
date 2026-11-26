# -*- coding: utf-8 -*-
"""Admission-controlled launcher for kamikaze runs (T17/T18, 2026-08-06).

    python -X utf8 scripts/kmk_launch.py --host farm --from 2022-06-01 \
        --steps 150 --mults 3 --caps 1,2,3,4 --deps 10000,50000

WHY THIS EXISTS. study.dispatch_configs has admission control - memory
sizing from the fleet policy and wait_for_io_headroom. Kamikaze runs are
launched straight over ssh and have NONE of it, and today that cost an
incident: six full-window (302M-tick) runs started at once, the farm's
single /data volume hit io full avg60 = 31% against a 20% ceiling, swap
climbed to 6.4 GB and available memory fell to 21 of 46 GB. That is the
documented 2026-08-04 wedge, re-created by hand because the safe path
existed only in a different tool.

So: same policy, same ceilings, applied where kamikaze work is actually
born. Launches at most `available` runs (target minus what is already
running), refuses to start anything while the volume is stalled, and
holds the rest in a queue until slots free up.
"""
from __future__ import annotations

import argparse
import itertools
import os
import re
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)
from python_bridge.catalog import cardfile  # noqa: E402  (T-231: cards may be .json.gz)


def plain_base_card(path: str) -> str:
    """The base card as a PLAIN .json file. Since T-231 the champion card on disk
    may be its .json.gz twin (06.09 22:00: the T-236 mini died on FileNotFoundError);
    the farm-side study reads the shipped copy with a plain json.load, so a
    compressed card is inflated into scratch/kmk_base/<name>.json here."""
    resolved = cardfile.resolve(path)
    if not resolved.endswith(cardfile.GZ):
        return resolved
    import json as _json
    dst = os.path.join(ROOT, "scratch", "kmk_base")
    os.makedirs(dst, exist_ok=True)
    plain = os.path.join(dst, cardfile.plain_name(os.path.basename(resolved)))
    with open(plain, "w", encoding="utf-8") as f:
        _json.dump(cardfile.read_json(resolved), f, ensure_ascii=False, separators=(",", ":"))
    return plain
sys.path.insert(0, ROOT)

from python_bridge.fleet_policy import (FARM_SLOT_CEILING, IO_FULL_PCT_CEILING,
                                        kamikaze_cap,
                                        target_workers)  # noqa: E402
from scripts.fleet import FARM_SSH, SSH_OPTS, sample_farm, sample_local  # noqa: E402

FARM_REPO = "/home/worker/setka"
POLL_SEC = 120


def _axis(spec: str, cast):
    """'champ' -> [None] (T-199: keep the champion's own per-side value)."""
    if spec.strip().lower() == "champ":
        return [None]
    return [cast(x) for x in spec.split(",")]


def build(args) -> list[dict]:
    caps = [int(x) for x in args.caps.split(",")] if args.caps else [None]
    levs = [int(x) for x in args.leverages.split(",")]
    pauses = [float(x) for x in args.pauses.split(",")]
    sss = [float(x) for x in args.step_scales.split(",")] if args.step_scales else [None]
    corrs = ([None] if not args.corrs
             else [None if x.strip().lower() == "champ" else float(x)
                   for x in args.corrs.split(",")])
    tss = [float(x) for x in args.tp_scales.split(",")] if args.tp_scales else [None]
    mstas = [int(x) for x in args.mult_starts.split(",")] if args.mult_starts else [None]
    mstos = [int(x) for x in args.mult_stops.split(",")] if args.mult_stops else [None]
    mlots = [float(x) for x in args.max_lots.split(",")] if args.max_lots else [None]
    combos = itertools.product(
        _axis(args.steps, int),
        [float(x) for x in args.mults.split(",")],
        _axis(args.tps, int),
        [float(x) for x in args.deps.split(",")],
        caps, levs, pauses, sss, corrs, tss, mstas, mstos, mlots)
    return [{"step": s, "mult": m, "tp": t, "dep": d, "cap": c, "lev": lv,
             "pause": ph, "ss": ss, "corr": cr, "ml2k": args.ml2_knee,
             "ts": ts, "msta": msta, "msto": msto, "mlot": mlot}
            for s, m, t, d, c, lv, ph, ss, cr, ts, msta, msto, mlot in combos]


def tag(c: dict, date_from: str, symbol: str | None = None,
        date_to: str | None = None) -> str:
    """Имя ЛОГА прогона на ферме; по нему же идёт пропуск уже посчитанного.

    ТРЕТЬЯ КОПИЯ ПРАВИЛА ИМЕНОВАНИЯ в этом проекте (карточку называет
    xau_kamikaze, отчёт ищет t199_screen, лог - вот это), и все три успели
    разойтись за сутки. Здесь конец окна не кодировался вовсе: четыре ГОДОВЫХ
    окна шумового пола дают четыре разных начала, поэтому логи не совпали, -
    но при повторе с ИСПРАВЛЕННЫМ ключом карточки пропуск по старому логу
    отправил все четыре мимо счёта за семь секунд. Конец окна теперь в имени.
    """
    w = date_from.replace("-", "")[2:6]
    if date_to:
        t = date_to.replace("-", "")[2:6]
        if t != "2607":     # окно по умолчанию - имя не меняем
            w = f"{w}-{t}"
    st = "C" if c["step"] is None else str(c["step"])
    tp = "C" if c["tp"] is None else str(c["tp"])
    sym = f"{symbol.upper()}_" if symbol else ""
    d = c["dep"]
    dtag = f"d{int(d / 100)}" if d >= 100 and d % 100 == 0 else f"d{int(d)}x"
    return (f"{sym}st{st}_ml{c['mult']:g}_tp{tp}_{dtag}"
            f"_w{w}" + (f"_k{c['cap']}" if c["cap"] else "")
            + (f"_lev{c['lev']}" if c.get("lev", 500) != 500 else "")
            + (f"_ph{int(c['pause'])}" if c.get("pause", 0) > 0 else "")
            + (f"_p{int(c.get('ml2k', 5))}_{c['corr']:g}_0"
               if c.get("corr") is not None else "")
            + (f"_ss{c['ss']:g}" if c.get("ss") else "")
            + (f"_msta{int(c['msta'])}" if c.get("msta") else "")
            + (f"_msto{int(c['msto'])}" if c.get("msto") is not None else "")
            + (f"_ts{c['ts']:g}" if c.get("ts") else "")
            + (f"_mlot{c['mlot']:g}" if c.get("mlot") is not None else ""))


def farm_base_card(args) -> str:
    """Path ON THE FARM of the shipped champion card (T-199)."""
    return f"scratch/kmk_base/{os.path.basename(args.base_card)}"


def cmd_for(c: dict, args, on_farm: bool = False) -> list[str]:
    a = ["--grid", "--from", args.date_from,
         "--steps", "champ" if c["step"] is None else str(c["step"]),
         "--mults", f"{c['mult']:g}",
         "--tps", "champ" if c["tp"] is None else str(c["tp"]),
         "--dep", str(int(c["dep"]))]
    if args.date_to:
        a += ["--to", args.date_to]
    if args.symbol:
        card = farm_base_card(args) if on_farm else args.base_card
        a += ["--symbol", args.symbol, "--base-card", card]
    if c.get("lev", 500) != 500:
        a += ["--leverage", str(c["lev"])]
    if c.get("pause", 0) > 0:
        a += ["--pause-hours", f"{c['pause']:g}"]
    if c.get("ss"):
        a += ["--step-scale", f"{c['ss']:g}"]
    if c.get("ts"):
        a += ["--tp-scale", f"{c['ts']:g}"]
    if c.get("msta"):
        a += ["--mult-start", str(int(c["msta"]))]
    if c.get("msto") is not None:
        a += ["--mult-stop", str(int(c["msto"]))]
    if c.get("mlot") is not None:
        a += ["--max-lot", f"{c['mlot']:g}"]
    if c.get("corr") is not None:
        # --ml2 'K,corr[,stop]': колено берётся из чемпиона вызывающим
        a += ["--ml2", f"{int(c.get('ml2k', 5))},{c['corr']:g},0"]
    if c["cap"]:
        a += ["--max-orders", str(c["cap"])]
    if args.dd_telemetry:
        a += ["--dd-telemetry"]
    return a


def ship(args) -> bool:
    """T-199: the farm's scripts/ are NOT synced by campaign preflight (it
    tars python_bridge only) - the farm's xau_kamikaze.py sat at 06.08 while
    the local one changed. Ship the study script and the champion card the
    same way preflight ships code: a tar over ssh stdin, then verify by
    listing. A launch on stale code would compute a different experiment
    silently, which is the exact class this project keeps paying for."""
    # СПИСОК ОБЯЗАН НЕСТИ ВСЕ ЗАВИСИМОСТИ ПРОГОНА, а не только его файл.
    # 03.09 я вынес правило имени в scripts/kmk_key.py, а сюда его не добавил -
    # ферма получила скрипт, импортирующий модуль, которого там нет, и
    # СЕМНАДЦАТЬ прогонов умерли с ModuleNotFoundError. Умерли молча: лог
    # создаётся при старте, и упавший прогон навсегда числится запущенным.
    # Поймал это монитор фермы через минуты после того, как его этому научили.
    files = ["scripts/xau_kamikaze.py", "scripts/kmk_key.py"]
    if args.symbol:
        dst = os.path.join(ROOT, "scratch", "kmk_base")
        os.makedirs(dst, exist_ok=True)
        local_copy = os.path.join(dst, os.path.basename(args.base_card))
        if os.path.abspath(local_copy) != os.path.abspath(args.base_card):
            import shutil
            shutil.copyfile(args.base_card, local_copy)
        files.append(f"scratch/kmk_base/{os.path.basename(args.base_card)}")
    import tarfile
    import io as _io
    buf = _io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tf:
        for rel in files:
            tf.add(os.path.join(ROOT, rel), arcname=rel)
    try:
        r = subprocess.run(["ssh", *SSH_OPTS, FARM_SSH,
                            f"cd {FARM_REPO} && mkdir -p scratch/kmk_base && tar xzf -"],
                           input=buf.getvalue(), capture_output=True, timeout=120)
        if r.returncode != 0:
            print(f"[kmk] отгрузка кода на ферму НЕ удалась (код {r.returncode}): "
                  f"{(r.stderr or b'')[-300:]!r}", flush=True)
            return False
        chk = subprocess.run(["ssh", "-n", *SSH_OPTS, FARM_SSH,
                              f"cd {FARM_REPO} && ls -la {' '.join(files)}"],
                             capture_output=True, text=True, timeout=60)
        print("[kmk] на ферме:\n" + (chk.stdout or "").strip(), flush=True)
        return chk.returncode == 0
    except Exception as e:      # noqa: BLE001
        print(f"[kmk] отгрузка кода упала: {e!r}", flush=True)
        return False


def _slot_price(args) -> float | None:
    """T-212: the cap prices a slot by THIS window's tick count, not by the
    gold constant - a four-year FX cell costs 9 GB, four times KMK_SLOT_MB."""
    if not (args.symbol and args.date_from and args.date_to):
        return None
    from python_bridge.fleet_policy import mem_per_worker_for
    return mem_per_worker_for(args.symbol.upper(), args.date_from, args.date_to)


def check_tick_window(args) -> bool:
    """Есть ли у ФЕРМЫ тики на запрошенное окно. Отказ ДО отправки, не через час.

    04.09 карта глубины по GBPJPY ушла на ферму с окном 2022-06-01..2026-07-28.
    Символ там есть, а вот окно кончается 2026-07-15 - и ДЕВЯТЬ прогонов умерли
    через пятьдесят минут с `tick_cache.CacheMiss`. Локально это же окно живёт,
    поэтому глазами не видно: у фермы своя лента, и спрашивать надо ЕЁ.
    Проверка стоит один ssh и снимает целый класс ночных потерь.
    """
    if not args.symbol:
        return True
    sym = args.symbol.upper()
    # Без --to окно ОТКРЫТОЕ: значит «до конца ленты фермы», а не до 9999 года.
    # 04.09 ночью четыре запуска подряд получили отказ именно на 9999-12-31 -
    # предохранитель отвечал на вопрос, которого никто не задавал. Открытый
    # конец закрывается концом лучшего окна фермы и записывается в args.
    want_from, want_to = args.date_from, (args.date_to or "9999-12-31")
    try:
        r = subprocess.run(["ssh", "-n", *SSH_OPTS, FARM_SSH,
                            f"ls {FARM_REPO}/tick_cache/{sym}_*.parquet 2>/dev/null"],
                           capture_output=True, text=True, timeout=60)
    except Exception as e:      # noqa: BLE001
        print(f"[kmk] проверку ленты снять не удалось ({e!r}) - иду дальше", flush=True)
        return True
    best = None
    cover = None
    for line in (r.stdout or "").split():
        base = os.path.basename(line)
        m = re.match(r"^%s_(\d{4}-\d\d-\d\d)_(\d{4}-\d\d-\d\d)_" % re.escape(sym), base)
        if not m:
            continue                      # _H1_/_M1_ и прочие - не тиковые окна
        a, b = m.group(1), m.group(2)
        if a <= want_from and b >= want_to:
            return True
        if best is None or b > best[1]:
            best = (a, b)
        # для открытого конца нужен самый длинный из тех, что ПОКРЫВАЮТ начало:
        # у CADJPY на ферме лежал обрезок 2026-06-15..2026-08 с самым поздним
        # концом и четырёхлетнее окно с более ранним - первая редакция брала
        # обрезок и отказывала трём символам подряд (05.09).
        if a <= want_from and (cover is None or b > cover[1]):
            cover = (a, b)
    if not args.date_to and cover is not None:
        args.date_to = cover[1]
        print(f"[kmk] окно без --to: беру конец ленты фермы {sym} {want_from}..{cover[1]}", flush=True)
        return True
    if best is None:
        print(f"[kmk] ОТКАЗ: на ферме нет тиковых окон для {sym} вовсе", flush=True)
        return False
    print(f"[kmk] ОТКАЗ: ферме нужен {sym} {want_from}..{want_to}, "
          f"а её лучшее окно {best[0]}..{best[1]}. Прогоны умерли бы через "
          f"час с CacheMiss - поправьте --to или синхронизируйте кэш.", flush=True)
    return False


def pull(args) -> None:
    """Bring the study cards back: scp run_catalog/KMK_<SYMBOL>/*.json."""
    name = f"KMK_{args.symbol.upper()}" if args.symbol else "XAU_KAMIKAZE"
    dst = os.path.join(ROOT, "run_catalog", name)
    os.makedirs(dst, exist_ok=True)
    r = subprocess.run(["scp", *[o for o in SSH_OPTS if o != "-n"],
                        f"{FARM_SSH}:{FARM_REPO}/run_catalog/{name}/*.json", dst],
                       capture_output=True, text=True, timeout=600)
    n = len([f for f in os.listdir(dst) if f.endswith(".json")])
    print(f"[kmk] забрано с фермы -> {dst}: {n} карточек (scp код {r.returncode})",
          flush=True)


def _budget_slots():
    """T-240: the operator's core budget (scripts/farm_budget.py), or None.
    Loaded by path: scripts/ is not on sys.path here, only the repo root."""
    try:
        import importlib.util
        spec = importlib.util.spec_from_file_location(
            "farm_budget_kmk", os.path.join(os.path.dirname(os.path.abspath(__file__)), "farm_budget.py"))
        m = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(m)
        return m.slots()
    except Exception:                                    # noqa: BLE001
        return None


def my_runs_on(host: str) -> int:
    """Сколько МОИХ прогонов (xau_kamikaze) идёт на этом хосте.

    T-199 (02.09): --cap-runs задумывался как потолок СВОИХ прогонов, а
    работал как потолок ВСЕХ процессов фермы: проба fleet.py считает
    воркерами и remote_worker, и batch_runner, и камикадзе разом (это
    верно для ёмкости по памяти), а available = cap - все_воркеры уходил
    в минус при живом соседе. Живьём: джокер держал 49 воркеров, и
    камикадзе не стартовал НИ РАЗУ при 60 ГБ свободной памяти и 65
    свободных ядрах. Ресурсный потолок по-прежнему считает всех - меняется
    только то, к чему применяется СВОЙ кап.

    T-201 (03.09): счёт был РОВНО ВДВОЕ завышен, и это держало ферму на
    половине. launch_remote пускает прогон как `ssh 'cd ... && setsid nohup
    venv/bin/python ... xau_kamikaze.py --grid ... &'`, и после старта на
    хосте остаётся ЖИТЬ обёртка `bash -c` с той же строкой в argv - а
    `pgrep -f` матчит по полной командной строке и считает обоих. Замер
    03.09 07:45: pgrep дал 66, живых питонов 33, обёрток 33, суммарный CPU
    камикадзе 3303 процента (то есть 33 ядра). При капе 60 пусковик видел
    66 и отказывался пускать, имея 27 свободных слотов - ровно тот вечный
    недогруз ("50-63 ядра максимум"), который до сих пор чинили руками.
    Отсюда: считать по comm, а не по argv. У настоящего прогона comm это
    python, у обёртки - bash; форма пути (venv/bin/python или ./venv/...)
    на comm не влияет, в отличие от якоря по началу строки."""
    cmd = (r"ps -eo comm=,args= | grep -c "
           r"'^python[0-9.]*  *.*xau_kamikaze\.py --grid' || true")
    try:
        if host == "farm":
            r = subprocess.run(["ssh", "-n", *SSH_OPTS, FARM_SSH, cmd],
                               capture_output=True, text=True, timeout=45)
        else:
            r = subprocess.run(["bash", "-lc", cmd], capture_output=True,
                               text=True, timeout=30)
        return int((r.stdout or "0").strip().splitlines()[-1] or 0)
    except Exception:       # noqa: BLE001 - счёт вспомогательный
        return 0


def launch_local(c: dict, args) -> bool:
    log = os.path.join(ROOT, "logs", f"kmk_{tag(c, args.date_from, args.symbol, args.date_to)}.log")
    py = sys.executable
    a = [py, "-X", "utf8", "-u", os.path.join(ROOT, "scripts", "xau_kamikaze.py")]
    a += cmd_for(c, args)
    with open(log, "wb") as f:
        p = subprocess.Popen(a, cwd=ROOT, stdout=f, stderr=subprocess.STDOUT,
                             creationflags=getattr(subprocess, "DETACHED_PROCESS", 0))
    time.sleep(3)
    return p.poll() is None     # still alive = started


def launch_farm(c: dict, args) -> bool:
    """Start one run on the farm. True if it is actually running.

    ssh does NOT reliably return when the remote command backgrounds
    itself: it waits on the session's channel even though setsid+nohup have
    already detached the child. The first real use of this launcher died
    exactly there - subprocess.TimeoutExpired after 60 s, the exception
    escaped, and the queue was abandoned with one job left. The run it had
    just started was ALIVE the whole time. A false negative is as bad as
    the false positives chased all day: the tool must check the FACT, not
    the exit path.
    """
    name = tag(c, args.date_from, args.symbol, args.date_to)
    # T-199 (02.09): a run whose farm log already exists was LAUNCHED before
    # (possibly still computing) - relaunching would double-compute and race
    # on the card. The study itself skips existing CARDS, but a card appears
    # only at the end; the log appears at the start. Skip on the log.
    try:
        r0 = subprocess.run(["ssh", "-n", *SSH_OPTS, FARM_SSH,
                             f"test -f {FARM_REPO}/logs/kmk_{name}.log && echo yes"],
                            capture_output=True, text=True, timeout=30)
        if "yes" in (r0.stdout or ""):
            print(f"[kmk] {name}: на ферме уже есть лог запуска - пропускаю "
                  f"(считается или посчитан)", flush=True)
            # "skipped", НЕ True. Раньше пропуск возвращал True и был
            # неотличим от пуска, и это стоило дважды: вызывающий печатал
            # "запущен" (враньё в логе), а главное - пропуск СЪЕДАЛ слот из
            # бюджета free и платил полную паузу. На повторном заходе
            # пусковик тратил все 30 свободных слотов на 30 пропусков и
            # уходил спать на POLL_SEC при половине простаивающей фермы
            # (03.09: EURGBP "ставился" 20 минут, не запустив ничего).
            return "skipped"
    except Exception:       # noqa: BLE001 - проверка вспомогательная
        pass
    inner = " ".join(cmd_for(c, args, on_farm=True))
    remote = (f"cd {FARM_REPO} && setsid nohup venv/bin/python -X utf8 -u "
              f"scripts/xau_kamikaze.py {inner} > logs/kmk_{name}.log 2>&1 "
              f"< /dev/null & echo started")
    try:
        subprocess.run(["ssh", "-n", *SSH_OPTS, FARM_SSH, remote],
                       capture_output=True, timeout=45)
    except subprocess.TimeoutExpired:
        pass        # the detach itself is what hangs ssh - verify below
    except Exception as e:      # noqa: BLE001
        print(f"[kmk] ssh не отработал: {e!r} - проверяю факт", flush=True)
    # verification: did a log file for this run appear on the farm?
    for _ in range(6):
        time.sleep(5)
        try:
            r = subprocess.run(
                ["ssh", "-n", *SSH_OPTS, FARM_SSH,
                 f"test -f {FARM_REPO}/logs/kmk_{name}.log && echo yes"],
                capture_output=True, text=True, timeout=30)
            if "yes" in (r.stdout or ""):
                return True
        except Exception:       # noqa: BLE001
            continue
    return False


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--host", choices=("local", "farm"), default="farm")
    ap.add_argument("--from", dest="date_from", required=True)
    ap.add_argument("--steps", required=True)
    ap.add_argument("--mults", required=True)
    ap.add_argument("--tps", default="95")
    ap.add_argument("--deps", default="10000")
    ap.add_argument("--caps", default="")
    ap.add_argument("--dd-telemetry", action="store_true")
    ap.add_argument("--per-worker-gb", type=float, default=6.0,
                    help="RAM per run. A FULL-window gold run measured 9-12 "
                         "GB today; the 6-month window is ~2-4. Default is "
                         "the middle - pass the real number for long windows")
    ap.add_argument("--cap-runs", type=int, default=0,
                    help="hard ceiling on concurrent runs regardless of policy")
    ap.add_argument("--stagger-sec", type=float, default=20.0,
                    help="пауза между пусками. 20 - цена холодного старта "
                         "ЗОЛОТА; для коротких FX-камикадзе она делает подачу "
                         "медленнее расхода (T-201, 03.09), ставить 3-5")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--symbol", default=None,
                    help="T-199: FX symbol; requires --base-card")
    ap.add_argument("--no-manifest", action="store_true",
                    help="не строить манифест опыта (T-320); причина - в журнал смены")
    ap.add_argument("--manifest-mode", default="warn", choices=("warn", "refuse"),
                    help="warn печатает и пишет срабатывание, refuse останавливает пуск")
    ap.add_argument("--task", default="", help="задача реестра: без предсказания отказ")
    ap.add_argument("--base-card", default=None,
                    help="T-199: local path of the champion card (shipped "
                         "to the farm as scratch/kmk_base/<name>)")
    ap.add_argument("--to", dest="date_to", default=None,
                    help="window end passed to the study (FX: 2026-03-22)")
    ap.add_argument("--leverages", default="500",
                    help="comma list of account leverages (T-199 axis: 500,40)")
    ap.add_argument("--pauses", default="0",
                    help="T-199 stage 2: comma list of hours to wait after a "
                         "stop-out before the next buy-in (0 = next tick)")
    ap.add_argument("--step-scales", default="",
                    help="T-199: множители к шагу чемпиона, напр '0.5,1,2'")
    ap.add_argument("--corrs", default="",
                    help="T-199: коррекции множителя с колена, напр "
                         "'champ,0,-0.02,-0.05' (champ = не трогать)")
    ap.add_argument("--ml2-knee", type=int, default=5,
                    help="колено, с которого действует коррекция (--corrs)")
    ap.add_argument("--tp-scales", default="",
                    help="T-199: множители к тейку чемпиона, напр '0.5,1,2'")
    ap.add_argument("--mult-starts", default="",
                    help="T-199: колена начала множителя, напр '1,2,4'")
    ap.add_argument("--mult-stops", default="",
                    help="T-199: НЕ ось лота (no-op без ярусов level2/3) - "
                         "только для проверки вырожденности stop < start")
    ap.add_argument("--max-lots", default="",
                    help="T-199: потолки лота (коэффициент к базовому), "
                         "напр '5,25,100' - настоящая ось плато лестницы")
    ap.add_argument("--uncertified", action="store_true",
                    help="T-215: пустить базовую карточку без паспорта чемпиона (печатается в лог)")
    ap.add_argument("--pull", action="store_true",
                    help="only fetch finished cards from the farm and exit")
    ap.add_argument("--no-ship", action="store_true",
                    help="skip shipping the study script/card to the farm")
    args = ap.parse_args()
    if args.base_card and not args.pull:
        # T-215: a kamikaze map on a nominal champion is still a map, but it
        # must say so - without --uncertified the launch stops here. The cert
        # is keyed by the card's place in run_catalog, so it is checked on the
        # ORIGINAL path, before the plain copy replaces it (06.09).
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        from champion_judge import require_cert
        require_cert(cardfile.resolve(args.base_card), allow_uncertified=args.uncertified)
    if args.base_card:
        args.base_card = plain_base_card(args.base_card)
    if args.symbol and not args.base_card:
        ap.error("--symbol требует --base-card")
    if args.pull:
        pull(args)
        return

    queue = build(args)
    print(f"[kmk] заданий: {len(queue)}")
    for c in queue:
        print("   ", tag(c, args.date_from, args.symbol, args.date_to))
    # Окно ленты проверяется и в СУХОМ прогоне: сухой прогон существует, чтобы
    # увидеть отказ до отправки, а до 04.09 он выходил раньше проверки и
    # показывал здоровые задания там, где боевой запуск получал ОТКАЗ.
    if args.host == "farm" and not args.no_ship:
        if not check_tick_window(args):
            sys.exit(2)
    # МАНИФЕСТ ОПЫТА (T-320) СТОИТ ЗДЕСЬ И НИГДЕ БОЛЬШЕ. Раньше нельзя: check_tick_window
    # выше МУТИРУЕТ args.date_to при открытом конце окна, и манифест напечатал бы не то
    # окно, которое посчитается. Позже нельзя: сухой прогон существует ровно для того,
    # чтобы увидеть отказ ДО отправки, а после ship() код и карточка уже на ферме.
    if args.base_card and not getattr(args, "no_manifest", False):
        try:
            sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
            from experiment_manifest import check_or_die
            axes = {k: sorted({c.get(k) for c in queue}) for k in
                    ("step", "mult", "tp", "dep", "lev", "ss", "ts", "pause")}
            levers = ["ось:%s" % k for k, v in axes.items() if len(v) > 1]
            check_or_die(args.base_card, None, levers,
                         mode=getattr(args, "manifest_mode", "warn"),
                         task=getattr(args, "task", None) or None,
                         legs=[args.symbol] if args.symbol else None,
                         legs_measure=getattr(args, "legs_measure", None)
                         or "одна нога, задана ключом --symbol",
                         recipe={"profile": getattr(args, "profile", None),
                                 "date_from": args.date_from, "date_to": args.date_to,
                                 "leverage": sorted({c.get("lev") for c in queue}),
                                 "deposit": sorted({c.get("dep") for c in queue})})
        except SystemExit:
            raise
        except Exception as exc:                            # noqa: BLE001
            # Манифест - сторож, а не участник счёта: его поломка не смеет ронять пуск,
            # но и молчать о себе не должна.
            print("[kmk] манифест не построен (%s: %s) - пуск продолжается"
                  % (type(exc).__name__, str(exc)[:120]))
    if args.dry_run:
        return
    if args.host == "farm" and not args.no_ship:
        if not ship(args):
            print("[kmk] без отгрузки кода запуск на ферме - это ДРУГОЙ опыт; стоп")
            return

    sample = sample_local if args.host == "local" else sample_farm
    launch = launch_local if args.host == "local" else launch_farm

    while queue:
        s = sample()
        # РЕСУРСНЫЙ потолок считает ВСЕХ (память/ядра/в-в общие), а --cap-runs
        # применяется к СВОИМ прогонам - см. my_runs_on(). Раньше cap=cap_runs
        # шёл в target_workers, и сосед с 49 воркерами делал available
        # отрицательным навсегда.
        # ПОТОЛОК БЕРЁТСЯ ИЗ ПОЛИТИКИ, А НЕ ЛИТЕРАЛОМ. Здесь стояло 64 - копия,
        # отставшая от FARM_SLOT_CEILING (72) и РЕЗАВШАЯ сильнее оригинала:
        # 03.09 при 69 живых воркерах она давала available 0, и пусковик спал
        # "упор: cap", хотя политика разрешала ещё три. Ровно тот класс, про
        # который предупреждает комментарий у самой константы: число некуда
        # деть, кроме как в литерал, и литералы расходятся.
        cap = target_workers(s, args.per_worker_gb, cap=FARM_SLOT_CEILING)
        if not s.reachable:
            print(f"[kmk] {args.host} недоступна ({s.error}) - жду")
            time.sleep(POLL_SEC)
            continue
        # the volume, not the CPU, is the thing that wedges - never add load
        # while it is stalled, however many cores are idle
        if s.io_full_pct is not None and s.io_full_pct > IO_FULL_PCT_CEILING:
            print(f"[kmk] стойло в/в {s.io_full_pct:.0f}% > "
                  f"{IO_FULL_PCT_CEILING:.0f}% - НЕ добавляю, жду разгрузки")
            time.sleep(POLL_SEC)
            continue
        mine = my_runs_on(args.host)
        # T-201 (03.09): кап камикадзе СЧИТАЕТСЯ из измеренной цены прогона,
        # а не пишется литералом в каждой цепочке - те разошлись за одну ночь
        # (12/18/10/60), и нити вставали при живой ферме.
        # `mine` ПЕРЕДАЁТСЯ В КАП, и это не косметика: свободная память уже
        # не содержит того, что заняли живые прогоны, поэтому "сколько влезет
        # в свободную" - ДОБАВКА, а не общий потолок. Без этого аргумента
        # формула вычитала их дважды и при честной цене слота велела бы
        # сократить втрое работающую ферму с нулевым давлением памяти.
        my_cap = (args.cap_runs if args.cap_runs
                  else kamikaze_cap(s.mem_avail_gb, s.cores, running=mine,
                                    slot_mb=_slot_price(args)))
        # T-240: the operator's core budget (scripts/farm_budget.py) caps the
        # launcher too - "Ферма - 9 ядер" used to live in chat only, and the
        # night after it this loop fed 10 at a time by its own policy.
        budget = _budget_slots()
        if budget and my_cap > budget:
            my_cap = budget
        free = max(0, min(cap.available, my_cap - mine))
        if free <= 0:
            why = ("свой кап" if my_cap - mine <= cap.available
                   else cap.limited_by)
            print(f"[kmk] свободных слотов нет (моих {mine} из {my_cap}, "
                  f"на ферме всего {s.workers}, ресурсный потолок {cap.target}, "
                  f"упор: {why}) - жду, в очереди {len(queue)}")
            time.sleep(POLL_SEC)
            continue
        started = 0
        while started < free and queue:
            c = queue.pop(0)
            # ONE failed launch must never abandon the queue - that is how
            # the first run of this launcher lost a job (2026-08-06)
            try:
                ok = launch(c, args)
            except Exception as e:      # noqa: BLE001
                ok, e_txt = False, repr(e)
                print(f"[kmk] {tag(c, args.date_from, None, args.date_to)}: запуск упал {e_txt}",
                      flush=True)
            if ok == "skipped":
                # ПРОПУСК НЕ ТРАТИТ НИ СЛОТ, НИ ПАУЗУ: он не добавил нагрузки,
                # значит бюджет free не израсходован, и ждать нечего.
                continue
            started += 1
            if ok:
                print(f"[kmk] запущен {tag(c, args.date_from, None, args.date_to)} "
                      f"({len(queue)} осталось)", flush=True)
            else:
                queue.append(c)     # back of the line, try again later
                print(f"[kmk] {tag(c, args.date_from, None, args.date_to)}: не подтвердился - "
                      f"вернул в очередь ({len(queue)})", flush=True)
            # ПАУЗА МЕЖДУ ПУСКАМИ. Держит от одновременных холодных стартов:
            # окно материализуется на старте, и N сразу - свой скачок памяти
            # (замер 2026-08-06, ЗОЛОТО). Но 20 с - это 42 прогона за 17 минут
            # на символ, а FX-камикадзе с депозитом 300 сгорает за минуты:
            # 03.09 ферма стояла на 30 прогонах из 60 не из-за капа, а потому
            # что ПОДАЧА медленнее РАСХОДА. Слот камикадзе стоит 1.4 ГБ при
            # 148 свободных - скачка тут нет, и пауза стала флагом.
            time.sleep(args.stagger_sec)
        if queue:
            time.sleep(POLL_SEC)
    print("[kmk] все задания запущены")


if __name__ == "__main__":
    main()
