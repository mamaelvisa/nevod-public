# -*- coding: utf-8 -*-
"""T-288: разбор памяти ЖИВОГО воркера по smaps - приватное против общего.

ЗАЧЕМ. Цена слота на ферме - это ПРИВАТНАЯ память воркера: общая лента отображается
один раз на машину и делится всеми. Разбор по коду 14.09 дал модель "приват = 64 байта
на тик плюс 165 МБ" и сошёлся с тремя замерами с ошибкой 0.3%, но сами замеры были
сняты рукой. Здесь они снимаются прибором и на ПЛАТО, а не в случайный момент разгона:
первый же ручной опрос 16.09 показал 1 574 МБ на 201-й секунде там, где модель обещает
3 122 - и это был разгон, а не опровержение.

ЧТО ЧЕСТНО, А ЧТО НЕТ. smaps НЕ УМЕЕТ подписывать анонимные отображения именами
массивов: привязка к массивам остаётся выводом из кода (path:line, T-288 14.09), а этот
прибор проверяет СУММУ. Утверждение "столько несёт bar_range_pips" по smaps недоказуемо
и здесь не делается.

    python -X utf8 scripts/t288_smaps_probe.py --seconds 600 --ticks 46200000
    python -X utf8 scripts/t288_smaps_probe.py --self-test
"""
import argparse
import io
import json
import os
import re
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "docs", "reports")
HOST = "worker@192.0.2.40"
KEY = os.path.expanduser("~/.ssh/remote_ed25519")
KNOWN = os.path.expanduser("~/.ssh/known_hosts")

# МОДЕЛЬ ПРИВАТНОЙ ПАМЯТИ (T-288, разбор 14.09 с path:line на каждое слагаемое):
# падёные bid и ask по 16 байт на СТОРОНУ (32), spread_points 8 на обе стороны,
# bar_range_pips 8, schedule_idx_per_tick 8 на сторону (16) - итого 64 байта на тик.
BYTES_PER_TICK = 64
BASE_MB = 165.0

REMOTE = (
    "for p in $(pgrep -f remote_worker); do "
    "  s=$(grep -E '^(Private_Clean|Private_Dirty|Shared_Clean|Rss):' "
    "      /proc/$p/smaps_rollup 2>/dev/null | tr -s ' ' | tr '\\n' ' '); "
    "  e=$(ps -o etimes= -p $p 2>/dev/null | tr -d ' '); "
    "  j=$(tr '\\0' ' ' < /proc/$p/cmdline 2>/dev/null | tr -s ' '); "
    "  [ -n \"$s\" ] && echo \"PID $p ETIME $e $s CMD $j\"; "
    "done"
)


def model_mb(ticks):
    """Сколько приватной памяти модель обещает окну в `ticks` тиков."""
    return float(ticks) * BYTES_PER_TICK / (1024.0 * 1024.0) + BASE_MB


def parse(line):
    """Строка удалённого опроса -> запись про один воркер, или None."""
    m = re.match(r"PID (\d+) ETIME (\d+) (.*) CMD (.*)$", line.strip())
    if not m:
        return None
    pid, et, fields, cmd = m.group(1), int(m.group(2)), m.group(3), m.group(4)
    vals = {}
    for k, v in re.findall(r"(\w+):\s*(\d+)\s*kB", fields):
        vals[k] = int(v) / 1024.0
    if "Private_Clean" not in vals:
        return None
    job = ""
    jm = re.search(r"farm_pool/([^/]+)/([^/ ]+)", cmd)
    if jm:
        job = jm.group(1) + "/" + jm.group(2)
    return {"pid": int(pid), "etime": et, "job": job,
            "private_mb": vals.get("Private_Clean", 0.0) + vals.get("Private_Dirty", 0.0),
            "shared_mb": vals.get("Shared_Clean", 0.0),
            "rss_mb": vals.get("Rss", 0.0)}


def poll():
    cmd = ["ssh", "-o", "UserKnownHostsFile=%s" % KNOWN,
           "-o", "StrictHostKeyChecking=no", "-i", KEY, HOST, REMOTE]
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=180)
    except Exception:                                          # noqa: BLE001
        return []
    return [x for x in (parse(ln) for ln in r.stdout.splitlines()) if x]


def observe(seconds, every, ticks):
    t0 = time.time()
    peak = {}
    while time.time() - t0 < seconds:
        rows = poll()
        for r in rows:
            cur = peak.get(r["pid"])
            if cur is None or r["private_mb"] > cur["private_mb"]:
                peak[r["pid"]] = r
        if rows:
            best = max(rows, key=lambda x: x["private_mb"])
            print("%5.0f s: воркеров %2d, приват максимум %7.1f МБ (возраст %d с), "
                  "общее %7.1f МБ" % (time.time() - t0, len(rows), best["private_mb"],
                                      best["etime"], best["shared_mb"]), flush=True)
        else:
            print("%5.0f s: живых воркеров нет" % (time.time() - t0), flush=True)
        time.sleep(every)
    return peak


def from_log(path):
    """Пики из ЛОГА опроса - на случай, когда наблюдение прервано.

    16.09: зонд остановлен, как только ферма освободилась, и сводка не успела
    записаться, хотя в логе есть каждая строка. Восстанавливается ДВА пика, и это
    важнее одного: под НАГРУЗКОЙ (десять и больше живых воркеров) и на ИСХОДЕ, когда
    ленту держат единицы. Разница между ними - не шум, а граница между приватным и
    общим, которая ездит вместе с числом держателей.
    """
    hot, cold = None, None
    for ln in io.open(path, encoding="utf-8", errors="replace"):
        m = re.search(r"(\d+) s: воркеров\s+(\d+), приват максимум\s+([\d.]+) МБ "
                      r"\(возраст (\d+) с\), общее\s+([\d.]+)", ln)
        if not m:
            continue
        # RSS в строке лога не печатался, и он ВОССТАНАВЛИВАЕТСЯ суммой, а не берётся
        # с потолка: у этих воркеров Rss = Private + Shared_Clean с точностью до
        # четырёх килобайт (сверено на живом опросе 16.09).
        r = {"t": int(m.group(1)), "workers": int(m.group(2)),
             "private_mb": float(m.group(3)), "etime": int(m.group(4)),
             "shared_mb": float(m.group(5)), "pid": 0, "job": "(из лога)",
             "rss_mb": float(m.group(3)) + float(m.group(5))}
        if r["workers"] >= 10:
            if hot is None or r["private_mb"] > hot["private_mb"]:
                hot = r
        elif r["private_mb"] > 100.0:
            if cold is None or r["private_mb"] > cold["private_mb"]:
                cold = r
    return hot, cold


def render(peak, ticks):
    want = model_mb(ticks)
    lo, hi = want * 0.9, want * 1.1
    rows = sorted(peak.values(), key=lambda x: -x["private_mb"])
    L = ["T-288: ПРИВАТНАЯ ПАМЯТЬ ЖИВОГО ВОРКЕРА ПРОТИВ МОДЕЛИ",
         "модель: %d байт на тик + %.0f МБ; окно %d тиков -> %.0f МБ, полоса +-10%%: "
         "%.0f..%.0f" % (BYTES_PER_TICK, BASE_MB, ticks, want, lo, hi),
         "",
         "%-8s %8s %10s %10s %10s  %s" % ("pid", "возраст", "приват МБ", "общее МБ",
                                          "RSS МБ", "задание"),
         "-" * 78]
    for r in rows[:20]:
        L.append("%-8d %8d %10.1f %10.1f %10.1f  %s" % (
            r["pid"], r["etime"], r["private_mb"], r["shared_mb"], r["rss_mb"],
            r["job"][:34]))
    if rows:
        best = rows[0]
        err = 100.0 * (best["private_mb"] - want) / want
        L += ["-" * 78,
              "ПИК ПО ВСЕМ ВОРКЕРАМ: %.1f МБ против модели %.1f - ошибка %+.1f%%"
              % (best["private_mb"], want, err),
              "ВЕРДИКТ: %s" % ("модель подтверждена, попадание в полосу +-10%"
                               if lo <= best["private_mb"] <= hi else
                               "МОДЕЛЬ НЕ ПОДТВЕРЖДЕНА - промах за полосу +-10%"),
              "",
              "ОБЩЕЕ ПРОТИВ ПРИВАТНОГО: %.1f МБ ленты делится всеми воркерами машины,"
              % best["shared_mb"],
              "и именно поэтому цена слота считается по ПРИВАТНОМУ, а не по RSS: по RSS",
              "тот же воркер стоил бы %.1f МБ, и ферма впускала бы втрое меньше."
              % best["rss_mb"],
              "",
              "ЧЕГО ЭТОТ ЗАМЕР НЕ ГОВОРИТ: smaps не подписывает анонимные отображения",
              "именами массивов. Разбор на слагаемые - вывод ИЗ КОДА (T-288, 14.09,",
              "path:line на каждое), здесь проверена только СУММА."]
    return chr(10).join(L) + chr(10)


def self_test():
    assert abs(model_mb(46_200_000) - (46_200_000 * 64 / 1048576.0 + 165.0)) < 1e-6
    r = parse("PID 1338169 ETIME 201 Rss: 4135236 kB Private_Clean: 1470468 kB "
              "Private_Dirty: 140696 kB Shared_Clean: 2524072 kB CMD "
              "./venv/bin/python -m python_bridge.remote.remote_worker "
              "/home/worker/setka/scratch/farm_pool/study_t260_daily_AUDCAD_50480_e47b11/"
              "d20220604.json AUDCAD")
    assert r is not None and r["pid"] == 1338169 and r["etime"] == 201, r
    assert abs(r["private_mb"] - (1470468 + 140696) / 1024.0) < 1e-6, r
    assert abs(r["shared_mb"] - 2524072 / 1024.0) < 1e-6, r
    assert r["job"].endswith("d20220604.json"), r
    # МУСОР НЕ СТАНОВИТСЯ НУЛЁМ: строка без Private_* не даёт записи вообще
    assert parse("PID 1 ETIME 2 Rss: 10 kB CMD x") is None
    assert parse("что-то не то") is None
    # ВЕРДИКТ ЧИТАЕТСЯ В ОБЕ СТОРОНЫ
    want = model_mb(46_200_000)
    ok = render({1: {"pid": 1, "etime": 900, "private_mb": want, "shared_mb": 2465.0,
                     "rss_mb": 4038.0, "job": "j"}}, 46_200_000)
    assert "модель подтверждена" in ok, ok
    bad = render({1: {"pid": 1, "etime": 900, "private_mb": want * 0.5,
                      "shared_mb": 2465.0, "rss_mb": 4038.0, "job": "j"}}, 46_200_000)
    assert "НЕ ПОДТВЕРЖДЕНА" in bad, bad
    # ВОССТАНОВЛЕНИЕ ИЗ ЛОГА РАЗЛИЧАЕТ ДВА СОСТОЯНИЯ, и это главное в нём
    import tempfile
    fd, tmp = tempfile.mkstemp(suffix=".log", text=True)
    os.close(fd)
    io.open(tmp, "w", encoding="utf-8", newline=chr(10)).write(chr(10).join([
        "   83 s: воркеров 25, приват максимум  1546.8 МБ (возраст 52 с), общее  2172.9 МБ",
        "  224 s: воркеров 23, приват максимум  1843.3 МБ (возраст 222 с), общее  2360.5 МБ",
        "  477 s: воркеров  2, приват максимум  2800.4 МБ (возраст 200 с), общее  1419.4 МБ",
        "  522 s: воркеров  1, приват максимум     0.4 МБ (возраст 0 с), общее     3.1 МБ"]))
    hot, cold = from_log(tmp)
    os.unlink(tmp)
    assert hot and abs(hot["private_mb"] - 1843.3) < 1e-6, hot
    assert cold and abs(cold["private_mb"] - 2800.4) < 1e-6, cold
    # СТАРТУЮЩИЙ ВОРКЕР (0.4 МБ) НЕ СЧИТАЕТСЯ ПИКОМ НИ В КАКОМ СОСТОЯНИИ
    assert cold["workers"] == 2, cold
    print("самопроверка t288_smaps_probe: OK")
    return 0


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--seconds", type=float, default=600.0)
    ap.add_argument("--every", type=float, default=30.0)
    ap.add_argument("--ticks", type=float, default=46_200_000)
    ap.add_argument("--out", default=os.path.join(OUT, "T288_smaps_probe.txt"))
    ap.add_argument("--from-log", default="", help="восстановить пики из лога опроса")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args()
    if a.self_test:
        return self_test()
    if a.from_log:
        hot, cold = from_log(a.from_log)
        if hot is None:
            print("в логе нет строк с нагрузкой (10+ воркеров)")
            return 1
        peak = {1: hot}
        txt = render(peak, a.ticks)
        if cold is not None:
            txt += chr(10).join([
                "",
                "ВТОРОЙ ПИК - НА ИСХОДЕ, КОГДА ЛЕНТУ ДЕРЖАТ ЕДИНИЦЫ:",
                "  воркеров %d, приват %.1f МБ, общее %.1f МБ (под нагрузкой было "
                "%.1f и %.1f)" % (cold["workers"], cold["private_mb"],
                                  cold["shared_mb"], hot["private_mb"],
                                  hot["shared_mb"]),
                "  RSS почти не изменился - переехала ГРАНИЦА между приватным и общим:",
                "  smaps считает страницу общей, только пока её держат двое и более.",
                "  Значит цена слота обязана считаться по приросту ПОД НАГРУЗКОЙ.",
                ""])
        print(txt, end="")
        io.open(a.out, "w", encoding="utf-8", newline=chr(10)).write(txt)
        print("[T-288] отчёт:", a.out)
        return 0
    peak = observe(a.seconds, a.every, a.ticks)
    txt = render(peak, a.ticks)
    print(txt, end="")
    io.open(a.out, "w", encoding="utf-8", newline=chr(10)).write(txt)
    io.open(os.path.splitext(a.out)[0] + ".json", "w", encoding="utf-8",
            newline=chr(10)).write(json.dumps(
                {"ticks": a.ticks, "model_mb": model_mb(a.ticks),
                 "peak": list(peak.values())}, ensure_ascii=False, indent=1))
    print("[T-288] отчёт:", a.out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
