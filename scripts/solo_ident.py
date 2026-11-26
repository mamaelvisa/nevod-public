# -*- coding: utf-8 -*-
"""T-405: ОДИНОЧКА ПО ПРИЗНАКУ, А НЕ ПО ИМЕНИ - кто считает в своём процессе, без списка имён.

ОТКУДА. Одиночка - прогон, который сам себе воркер и сам себе драйвер (сверка с MT5, портфельный
прогон, сканер архива, история по годам). Два прибора спрашивают о ней: сторож живого кода
(scripts/claude_hooks/live_code_guard.py - можно ли править python_bridge) и scripts/run_health.py
(жив ли прогон и свободна ли машина). Оба узнавали одиночку по РУКОПИСНОМУ списку имён
fleet.SOLO_MARKERS, и список протух четыре раза: walk_forward (T-088), демоны подстрокой (T-093),
verify_catalog_run при 577 с CPU (T-105), t278_joint_shock при 99% ядра (21.09). Конституция это
решение запрещает дословно: "PUBLISH RULES, NOT LISTS".

ПРИЗНАК, НАЗВАННЫЙ ДО ПРИМЕНЕНИЯ. Процесс - считающая одиночка, если ВСЁ сразу:
  (а) это питон, и то, что ему велено исполнить (исполняемая позиция argv, не аргумент - урок T-028 и
      T-093: подстрока в аргументах работой не делает), - скрипт из scripts/ ЭТОГО дерева; скрипт
      соседнего worktree правит свой python_bridge, не наш;
  (б) он живёт не меньше MIN_AGE_S - короткие приборы (preflight, tasks.py, отчёт) не одиночки;
  (в) он СЧИТАЕТ: за жизнь не меньше LIFE_RATIO ядра ИЛИ на замере не меньше SAMPLE_SHARE ядра. Два
      порога, потому что run_health учит: итог с начала не есть темп - прогон, отработавший час и
      застрявший, держит большое число навсегда; а только замер пропускает одиночку, которая в эту
      секунду ждёт диск.
Имени в правиле нет. Дочерние процессы пула и воркеры ловятся маркерами, как и раньше.

ЦЕНА ОШИБКИ В ОБЕ СТОРОНЫ (п.3). Ложное срабатывание запрещает правку python_bridge на пустой машине и
здесь дороже пропуска. Поэтому: чужой питон (соседняя сессия в своём worktree, агент, редактор)
отсекается условием (а) по ПУТИ скрипта, а не по имени; простаивающие демоны и драйверы подачи,
ждущие ферму (CPU/время порядка 0.01-0.05), - условием (в). Остаётся настоящий риск: отчёт, считающий
дольше минуты на целом ядре, будет назван одиночкой, пока считает. Это верно по существу - он
импортирует python_bridge, - и снимается сам через минуты. Пропуск остаётся возможен у одиночки,
которая меньше минуты от роду, - её число ещё не успело описать исчезнувший код.

    python -X utf8 scripts/solo_ident.py --self-test
    python -X utf8 scripts/solo_ident.py            # живые одиночки на этой машине сейчас
"""
import argparse
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS = os.path.normcase(os.path.normpath(os.path.join(ROOT, "scripts")))
MIN_AGE_S = 60.0
LIFE_RATIO = 0.3
SAMPLE_SHARE = 0.2
#: the sample decides only for YOUNG processes (28.09 11:40, the first false alarm of the rule itself): a
#: Dukascopy downloader alive four hours at 0.05 of a core over its life hit 0.2 on a half-second sample while
#: unpacking, and blocked a command. Past this age the life ratio is meaningful and it alone decides
SAMPLE_AGE_MAX = 600.0
#: interpreter flags that take the next token as their value
_VALUED = ("-X", "-W", "-Q")


def script_of(cmdline: list, cwd: str = None) -> str:
    """The script python was TOLD TO RUN, absolute and normalised; None if it is not a script run."""
    if not cmdline:
        return None
    exe = os.path.basename(str(cmdline[0])).lower()
    if not exe.startswith("python"):
        return None
    i = 1
    while i < len(cmdline):
        t = str(cmdline[i])
        if t in _VALUED:
            i += 2
            continue
        if t in ("-c", "-m"):
            return None                     # code or a module - not a file under scripts/
        if t.startswith("-"):
            i += 1
            continue
        path = t if os.path.isabs(t) else os.path.join(cwd or "", t)
        return os.path.normcase(os.path.normpath(path))
    return None


def in_tree(script: str, scripts_dir: str = SCRIPTS) -> bool:
    return bool(script) and script.endswith(".py") and script.startswith(scripts_dir + os.sep)


def verdict(cmdline: list, cwd: str, age_s: float, cpu_s: float, share: float = None,
            scripts_dir: str = SCRIPTS) -> bool:
    """The rule itself, on plain numbers - so the self-test and the incident test can feed it tables."""
    if not in_tree(script_of(cmdline, cwd), scripts_dir):
        return False
    if age_s < MIN_AGE_S:
        return False
    life = (cpu_s / age_s) if age_s > 0 else 0.0
    young = age_s < SAMPLE_AGE_MAX
    return life >= LIFE_RATIO or (young and share is not None and share >= SAMPLE_SHARE)


def scan(psutil=None, sample_s: float = 0.0, exclude=(), now: float = None) -> list:
    """Live computing singletons: [{pid, script, age, life, share}]. sample_s > 0 also measures the share
    of one core over that interval (the hook keeps it short)."""
    if psutil is None:
        import psutil as _ps
        psutil = _ps
    now = time.time() if now is None else now
    cand = []
    for p in psutil.process_iter(["pid", "name", "cmdline", "create_time"]):
        try:
            info = p.info
            if info["pid"] in exclude or "python" not in (info.get("name") or "").lower():
                continue
            cmd = info.get("cmdline") or []
            try:
                cwd = p.cwd()
            except Exception:                                  # noqa: BLE001
                cwd = ""
            script = script_of(cmd, cwd)
            if not in_tree(script):
                continue
            age = now - float(info.get("create_time") or now)
            if age < MIN_AGE_S:
                continue
            t = p.cpu_times()
            cand.append((p, script, age, t.user + t.system, cmd, cwd))
        except Exception:                                      # noqa: BLE001
            continue
    shares = {}
    if sample_s and cand:
        time.sleep(sample_s)
        for p, _s, _a, c0, _cmd, _cwd in cand:
            try:
                t = p.cpu_times()
                shares[p.info["pid"]] = (t.user + t.system - c0) / sample_s
            except Exception:                                  # noqa: BLE001
                pass
    out = []
    for p, script, age, cpu, cmd, cwd in cand:
        share = shares.get(p.info["pid"])
        if verdict(cmd, cwd, age, cpu, share):
            out.append({"pid": p.info["pid"], "script": script, "age": round(age, 1),
                        "life": round(cpu / age, 3) if age else 0.0,
                        "share": None if share is None else round(share, 3),
                        "cmdline": " ".join(str(x) for x in cmd)})
    return out


def self_test() -> int:
    root = os.path.normcase(os.path.normpath(os.path.join(os.sep, "tree")))
    sd = os.path.join(root, "scripts")
    py = os.path.join(os.sep, "Python310", "python.exe")
    # THE FOUR KNOWN CASES (п.2), with the numbers of their incidents and NO name in the rule:
    #   T-088 walk_forward burning six cores; T-105 verify_catalog_run, 577 s CPU; t278_joint_shock, 62 min
    #   at 99% of a core - all computing singletons by the feature
    assert verdict([py, "-X", "utf8", os.path.join(sd, "walk_forward.py"), "--legs", "12"], root, 3600, 6 * 3600, None, sd)
    assert verdict([py, os.path.join(sd, "verify_catalog_run.py"), "--card", "x.json"], root, 640, 577, None, sd)
    assert verdict([py, "-X", "utf8", "scripts/t278_joint_shock.py"], root, 3720, 0.99 * 3720, None, sd)
    #   T-093, the daemon class: identification by SUBSTRING was the defect. A daemon is NOT a computing
    #   singleton (the queue manager at CPU/wall 0.05 must not block an edit), and a marker-like word in an
    #   ARGUMENT makes nothing a singleton
    assert not verdict([py, os.path.join(sd, "queue_manager.py")], root, 3 * 86400, 0.05 * 3 * 86400, 0.01, sd)
    assert not verdict([py, os.path.join(sd, "tasks.py"), "--title", "walk_forward"], root, 5, 5, 1.0, sd)
    # the cost side (п.3): a neighbour session's worktree, a driver waiting on the farm, a fresh short tool
    assert not verdict([py, os.path.join(os.sep, "nw3", "scripts", "t354.py")], root, 7200, 7200, 1.0, sd)
    assert not verdict([py, os.path.join(sd, "t366_rescue.py"), "--run"], root, 7200, 0.03 * 7200, 0.02, sd)
    assert not verdict([py, os.path.join(sd, "preflight.py")], root, 45, 44, 1.0, sd)
    # a singleton that in THIS second waits on disk is still caught by its life ratio; a fresh one by its sample
    assert verdict([py, os.path.join(sd, "t470_history.py")], root, 1800, 0.8 * 1800, 0.0, sd)
    assert verdict([py, os.path.join(sd, "t340_boundary_census.py")], root, 90, 10, 0.95, sd)
    # the rule's own first false alarm (28.09): a downloader, four hours alive, 0.05 of a core over its life,
    # caught on a burst - an old process is judged by its life, not by one half-second
    assert not verdict([py, os.path.join(sd, "fetch_dukascopy_ticks.py"), "USDCHF"], root, 4 * 3600, 0.05 * 4 * 3600, 0.5, sd)
    assert script_of([py, "-m", "python_bridge.remote.remote_worker"], root) is None
    assert script_of(["node.exe", os.path.join(sd, "x.py")], root) is None
    print("solo_ident self-test: OK")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--sample", type=float, default=2.0)
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()
    rows = scan(sample_s=a.sample, exclude={os.getpid()})
    if not rows:
        print("считающих одиночек нет (признак: скрипт из scripts/ этого дерева, >= %.0f с, "
              ">= %.1f ядра за жизнь или >= %.1f на замере)" % (MIN_AGE_S, LIFE_RATIO, SAMPLE_SHARE))
    for r in rows:
        print("pid %-7d жив %6.0f с, ядра за жизнь %.2f, на замере %s: %s" % (
            r["pid"], r["age"], r["life"], "-" if r["share"] is None else "%.2f" % r["share"], r["cmdline"][:120]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
