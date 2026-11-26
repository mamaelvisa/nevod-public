# -*- coding: utf-8 -*-
"""T-262: из чего состоит память воркера - ЧАСТНАЯ она или общая.

ЗАЧЕМ. Модель допуска фермы резервирует на воркер 300 МБ плюс 80 МБ на миллион
тиков (множитель 2.5 для чередующегося с гейтом ADX) - это 9-17 ГБ на четырёхлетнем
окне, и именно этот резерв держит потолок примерно в 20 воркеров при 188 ГБ.
Но подгонка по 824 карточкам даёт другую картину: внутри класса окон пик почти НЕ
зависит от числа тиков (у четырёхлетних база 8.1 ГБ и наклон 6.8 МБ на миллион).
Значит основную часть даёт не счёт, а КАРТА ЛЕНТЫ: сайдкары отдаются через mmap, и
тронутые страницы попадают в резидентную память как файловые - ОБЩИЕ для всех
воркеров на том же окне. Резервировать их как частные значит считать одну и ту же
ленту по десять раз.

ЧТО МЕРИТ. Снимки /proc/<pid>/smaps_rollup живых воркеров на ферме раз в интервал:
Rss (что видно в диспетчере), Pss (доля с учётом деления), Private_Dirty (то, что
воркер занял ТОЛЬКО для себя) и Shared_Clean (карта файлов, общая). Ответ, ради
которого прибор написан: какова доля частной памяти в пике - именно она и есть
настоящая цена одного слота.

    python -X utf8 scripts/t262_mem_profile.py --minutes 20
    python -X utf8 scripts/t262_mem_profile.py --minutes 5 --interval 15
    python -X utf8 scripts/t262_mem_profile.py --self-test
"""
import argparse
import io
import os
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
FIELDS = ("Rss", "Pss", "Pss_Anon", "Pss_File", "Pss_Shmem",
          "Private_Dirty", "Private_Clean", "Shared_Clean")
SNAP = ("pgrep -af remote_worker | grep -v pgrep | head -12; echo '--- SNAP'; "
        "for p in $(pgrep -f remote_worker | head -12); do echo \"pid $p\"; "
        "grep -E '^(Rss|Pss|Pss_Anon|Pss_File|Pss_Shmem|Private_Dirty|Private_Clean|"
        "Shared_Clean):' /proc/$p/smaps_rollup 2>/dev/null; done")


def _ssh(cmd: str, timeout: int = 120) -> str:
    from python_bridge.fleet_policy import FARM_HOST
    argv = ["ssh", "-o", "ConnectTimeout=15", FARM_HOST, cmd]
    known = os.path.expandvars(r"$USERPROFILE\.ssh\known_hosts")
    if os.path.exists(known):
        argv[1:1] = ["-o", "UserKnownHostsFile=" + known.replace("\\", "/")]
    try:
        p = subprocess.run(argv, capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        return ""
    return (p.stdout or "")


def parse_snapshot(out: str) -> dict:
    """Текст снимка -> {pid: {поле: КБ}}; строки команд игнорируются."""
    snaps, cur = {}, None
    for line in (out or "").splitlines():
        s = line.strip()
        if s.startswith("pid ") and s[4:].split()[0].isdigit():
            cur = s.split()[1]
            snaps[cur] = {}
            continue
        if cur and ":" in s:
            key, _, rest = s.partition(":")
            if key in FIELDS:
                parts = rest.split()
                if parts and parts[0].isdigit():
                    snaps[cur][key] = int(parts[0])
    return {p: v for p, v in snaps.items() if v}


def peak_by_pid(history: list) -> dict:
    """Пик по каждому pid - снимок с наибольшим Rss (состав берётся ИЗ НЕГО,
    иначе сложились бы максимумы разных моментов и сумма перестала бы сходиться)."""
    best: dict = {}
    for snap in history:
        for pid, vals in snap.items():
            if vals.get("Rss", 0) > best.get(pid, {}).get("Rss", -1):
                best[pid] = dict(vals)
    # процессы, мелькнувшие между снимками (в том числе сама проба), дают строки
    # по нулю и топят таблицу: воркер, не дошедший до мегабайта, ничего не говорит
    return {p: v for p, v in best.items() if v.get("Rss", 0) >= 1024}


def render(peaks: dict, samples: int, secs: float) -> str:
    L = ["ИЗ ЧЕГО СОСТОИТ ПАМЯТЬ ВОРКЕРА (T-262): снимков %d за %.0f мин" % (samples, secs / 60),
         "",
         "%-10s %9s %9s %10s %10s %11s %11s %8s" %
         ("pid", "Rss, ГБ", "Pss, ГБ", "Pss_Anon", "Pss_File", "частная, ГБ",
          "общая, ГБ", "частная %")]
    tot_r = tot_p = tot_priv = tot_anon = tot_file = 0.0
    for pid, v in sorted(peaks.items(), key=lambda kv: -kv[1].get("Rss", 0)):
        rss = v.get("Rss", 0) / 1048576.0
        pss = v.get("Pss", 0) / 1048576.0
        anon = v.get("Pss_Anon", 0) / 1048576.0
        filed = v.get("Pss_File", 0) / 1048576.0
        priv = (v.get("Private_Dirty", 0) + v.get("Private_Clean", 0)) / 1048576.0
        shared = v.get("Shared_Clean", 0) / 1048576.0
        tot_r += rss
        tot_p += pss
        tot_priv += priv
        tot_anon += anon
        tot_file += filed
        L.append("%-10s %9.2f %9.2f %10.2f %10.2f %11.2f %11.2f %7.0f%%" % (
            pid, rss, pss, anon, filed, priv, shared, 100 * priv / rss if rss else 0))
    if peaks:
        L += ["",
              "сумма пиков: Rss %.1f ГБ, Pss %.1f ГБ, ЧАСТНОЙ %.1f ГБ" % (tot_r, tot_p, tot_priv),
              "ПО ПРОИСХОЖДЕНИЮ: Pss_Anon %.1f ГБ (копия в памяти воркера), Pss_File %.1f ГБ "
              "(карта файла, делится)" % (tot_anon, tot_file),
              "ЭТО И ЕСТЬ МЕРКА РЕМАСТЕРИНГА (T-281): вид на сайдкары обязан ПЕРЕЛОЖИТЬ вес",
              "из Pss_Anon в Pss_File. Обе не сдвинулись - копию заставляет кто-то ещё.",
              "ЧИТАТЬ ТАК: слот стоит СТОЛЬКО, СКОЛЬКО ЗАНЯЛ ТОЛЬКО ДЛЯ СЕБЯ. Разница между Rss",
              "и частной памятью - это карта ленты: она общая для всех воркеров на том же окне,",
              "и резервировать её на каждого значит считать одну ленту по десять раз."]
    else:
        L.append("живых воркеров не найдено - мерить нечего (это ответ, а не сбой)")
    return "\n".join(L) + "\n"


def self_test() -> int:
    txt = ("1153246 ./venv/bin/python -m python_bridge.remote.remote_worker x\n"
           "--- SNAP\n"
           "pid 1153246\n"
           "Rss:              356312 kB\n"
           "Pss:              311712 kB\n"
           "Private_Clean:     19648 kB\n"
           "Private_Dirty:    269152 kB\n"
           "Shared_Clean:      67512 kB\n"
           "pid 1175568\n"
           "Rss:              282724 kB\n"
           "Private_Dirty:    196552 kB\n")
    snap = parse_snapshot(txt)
    assert set(snap) == {"1153246", "1175568"}, snap
    assert snap["1153246"]["Shared_Clean"] == 67512
    assert "Rss" in snap["1175568"] and snap["1175568"]["Private_Dirty"] == 196552
    assert parse_snapshot("") == {} and parse_snapshot("мусор") == {}
    grow = [{"7": {"Rss": 100_000, "Private_Dirty": 60_000}},
            {"7": {"Rss": 900_000, "Private_Dirty": 200_000}},
            {"7": {"Rss": 500_000, "Private_Dirty": 999_000}}]
    pk = peak_by_pid(grow)
    assert pk["7"]["Rss"] == 900_000 and pk["7"]["Private_Dirty"] == 200_000, pk   # состав из ТОГО снимка
    assert peak_by_pid([{"9": {"Rss": 8}}]) == {}, "мелькнувший процесс не строка таблицы"
    out = render({"7": {"Rss": 8 * 1048576, "Pss": 4 * 1048576,
                        "Pss_Anon": 3 * 1048576, "Pss_File": 1 * 1048576,
                        "Private_Dirty": 2 * 1048576, "Private_Clean": 0,
                        "Shared_Clean": 6 * 1048576}}, 3, 120.0)
    assert "частная" in out and "25%" in out, out
    # РАЗЛОЖЕНИЕ ПО ПРОИСХОЖДЕНИЮ - мерка T-281, без неё ремастеринг нечем судить
    assert "Pss_Anon 3.0 ГБ" in out and "Pss_File 1.0 ГБ" in out, out
    snap2 = parse_snapshot(chr(10).join(
        ["pid 5", "Pss_Anon:  7424000 kB", "Pss_File:  1024 kB"]))
    assert snap2["5"]["Pss_Anon"] == 7424000 and snap2["5"]["Pss_File"] == 1024, snap2
    assert "мерить нечего" in render({}, 1, 1.0)
    print("самопроверка t262_mem_profile: OK")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--minutes", type=float, default=20.0)
    ap.add_argument("--interval", type=float, default=30.0)
    ap.add_argument("--out", default=os.path.join(ROOT, "docs", "reports", "T262_mem_profile.txt"))
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args()
    if a.self_test:
        return self_test()
    t0, history = time.time(), []
    while time.time() - t0 < a.minutes * 60:
        snap = parse_snapshot(_ssh(SNAP))
        if snap:
            history.append(snap)
            top = max(snap.values(), key=lambda v: v.get("Rss", 0))
            print("[T-262] снимок %d: воркеров %d, крупнейший Rss %.2f ГБ" % (
                len(history), len(snap), top.get("Rss", 0) / 1048576.0), flush=True)
        time.sleep(max(5.0, a.interval))
    txt = render(peak_by_pid(history), len(history), time.time() - t0)
    print(txt, end="")
    io.open(a.out, "w", encoding="utf-8", newline="\n").write(txt)
    print("отчёт:", os.path.relpath(a.out, ROOT))
    return 0


if __name__ == "__main__":
    sys.exit(main())
