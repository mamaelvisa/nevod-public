# -*- coding: utf-8 -*-
"""T-293: плотность фермы ДО и ПОСЛЕ правки цены слота - опрос, а не впечатление.

ЗАЧЕМ ПРИБОР, А НЕ ГЛАЗА. Приёмка T-293 требует назвать числом две величины на одном и
том же окне: сколько воркеров ферма держит ОДНОВРЕМЕННО и сколько карточек в час она
выдаёт, - и показать, что придушенных пределом памяти ноль в КАЖДОМ опросе. Глазами это
не меряется: 14.09 ферма шла восемью воркерами при 143 ГБ свободных, и заметили это
только когда сравнили темп с прежним.

ЧТО СЧИТАЕТСЯ. Раз в период спрашивается scripts/farm_ps.py --json (воркеры, придушенные,
скоупы, бюджет) и считаются НОВЫЕ карточки в каталогах кампании - по времени изменения
файла, то есть без разбора содержимого. Темп - карточки за время наблюдения, приведённое
к часу; воркеры - медиана и максимум, потому что средний по разгону ничего не говорит.

table:ok - здесь не таблица прогона, а две сводки наблюдения за фермой; ни дохода, ни
пола, ни сделок у неё нет по природе величины.

    python -X utf8 scripts/t293_density_ab.py --label A --seconds 1800 --glob "T260_DAILY_AUDCAD*"
    python -X utf8 scripts/t293_density_ab.py --verdict A B
    python -X utf8 scripts/t293_density_ab.py --self-test
"""
import argparse
import glob as _glob
import io
import json
import os
import re
import statistics
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "docs", "reports")


def farm_snapshot():
    """Один опрос фермы; при сбое опроса возвращается None, а не выдуманный ноль."""
    try:
        r = subprocess.run([sys.executable, "-X", "utf8",
                            os.path.join(ROOT, "scripts", "farm_ps.py"), "--json"],
                           capture_output=True, text=True, timeout=240)
        return json.loads(r.stdout)
    except Exception:                                          # noqa: BLE001
        return None


def count_cards(mask, since):
    """Карточек, ИЗМЕНЁННЫХ после `since`, в каталогах по маске."""
    n = 0
    for d in _glob.glob(os.path.join(ROOT, "run_catalog", mask)):
        for root, _dirs, files in os.walk(d):
            for f in files:
                if not (f.endswith(".json") or f.endswith(".json.gz")):
                    continue
                try:
                    if os.path.getmtime(os.path.join(root, f)) > since:
                        n += 1
                except OSError:
                    pass
    return n


def observe(label, seconds, mask, every=60.0):
    t0 = time.time()
    samples = []
    while time.time() - t0 < seconds:
        s = farm_snapshot()
        if s is not None:
            s["t"] = time.time() - t0
            s["cards"] = count_cards(mask, t0)
            samples.append(s)
            print("[%s] %5.0f s: workers %2d, throttled %d, scopes %d, cards %d, "
                  "free %.0f GB" % (label, s["t"], s.get("workers", 0),
                                    s.get("throttled", 0), s.get("scopes", 0),
                                    s["cards"], s.get("avail_mb", 0) / 1024.0),
                  flush=True)
        time.sleep(max(1.0, every))
    live = [s["workers"] for s in samples if s.get("workers", 0) > 0]
    dur = max(1e-9, samples[-1]["t"] if samples else 1.0)
    cards = samples[-1]["cards"] if samples else 0
    res = {"label": label, "mask": mask, "samples": len(samples),
           "seconds": dur,
           "workers_median": statistics.median(live) if live else 0,
           "workers_max": max((s.get("workers", 0) for s in samples), default=0),
           "throttled_max": max((s.get("throttled", 0) for s in samples), default=0),
           "throttled_any": any(s.get("throttled", 0) for s in samples),
           "cards": cards,
           "cards_per_hour": cards * 3600.0 / dur,
           "avail_gb_min": min((s.get("avail_mb", 0) for s in samples),
                               default=0) / 1024.0,
           "swap_mb_max": max((s.get("swap_mb", 0) for s in samples), default=0),
           "raw": samples}
    p = os.path.join(OUT, "T293_density_%s.json" % label)
    io.open(p, "w", encoding="utf-8", newline=chr(10)).write(
        json.dumps(res, ensure_ascii=False, indent=1))
    print("[T-293] observation %s written: %s" % (label, p))
    return res


def from_log(path, label):
    """Наблюдение, восстановленное ИЗ ЛОГА опроса.

    ЗАЧЕМ. Сводка пишется в конце наблюдения, и прерванная мерка теряет всё, хотя в
    логе есть каждая строка. 16.09 рука A опыта T-293 была остановлена досрочно (ферма
    освободилась раньше, чем истёк срок наблюдения), и без этого разбора её пришлось бы
    считать заново.

    ТЕМП СЧИТАЕТСЯ ПО АКТИВНОМУ ОКНУ, А НЕ ПО ВСЕЙ ДЛИНЕ НАБЛЮДЕНИЯ: от первой строки
    с живым воркером до последней, где число карточек ещё росло. Иначе простой в конце
    разбавляет темп и наказывает ту руку, которая закончила раньше, - то есть лучшую.
    """
    rows = []
    for ln in io.open(path, encoding="utf-8", errors="replace"):
        m = re.match(r"\[.\]\s+(\d+) s: workers\s+(\d+), throttled (\d+), "
                     r"scopes (\d+), cards (\d+), free ([\d.]+) GB", ln.strip())
        if m:
            rows.append({"t": float(m.group(1)), "workers": int(m.group(2)),
                         "throttled": int(m.group(3)), "scopes": int(m.group(4)),
                         "cards": int(m.group(5)), "avail_mb": float(m.group(6)) * 1024})
    if not rows:
        raise SystemExit("в логе %s нет строк опроса" % path)
    start = next((r["t"] for r in rows if r["workers"] > 0), rows[0]["t"])
    last_grow = rows[0]["t"]
    for i in range(1, len(rows)):
        if rows[i]["cards"] > rows[i - 1]["cards"]:
            last_grow = rows[i]["t"]
    dur = max(1e-9, last_grow - start)
    live = [r["workers"] for r in rows if r["workers"] > 0]
    cards = max(r["cards"] for r in rows)
    return {"label": label, "mask": "(из лога %s)" % os.path.basename(path),
            "samples": len(rows), "seconds": dur,
            "workers_median": statistics.median(live) if live else 0,
            "workers_max": max(r["workers"] for r in rows),
            "throttled_max": max(r["throttled"] for r in rows),
            "throttled_any": any(r["throttled"] for r in rows),
            "cards": cards, "cards_per_hour": cards * 3600.0 / dur,
            "avail_gb_min": min(r["avail_mb"] for r in rows) / 1024.0,
            "swap_mb_max": 0, "raw": rows}


def verdict(a, b):
    L = ["T-293: ПЛОТНОСТЬ ФЕРМЫ ДО И ПОСЛЕ ЦЕНЫ ПО ЗАМЕРУ ОКНА",
         "",
         "%-22s %12s %12s %12s" % ("величина", a["label"], b["label"], "разница"),
         "-" * 62]

    def row(name, va, vb, pct=True):
        if pct and va:
            d = "%+11.1f%%" % (100.0 * (vb - va) / va)
        else:
            d = "%12.1f" % (vb - va)
        L.append("%-22s %12.1f %12.1f %s" % (name, va, vb, d))

    row("воркеров медиана", a["workers_median"], b["workers_median"])
    row("воркеров максимум", a["workers_max"], b["workers_max"])
    row("карточек в час", a["cards_per_hour"], b["cards_per_hour"])
    row("свободно ГБ минимум", a["avail_gb_min"], b["avail_gb_min"])
    row("своп МБ максимум", a["swap_mb_max"], b["swap_mb_max"], pct=False)
    L += ["-" * 62,
          "ПРИДУШЕННЫХ ПРЕДЕЛОМ ПАМЯТИ: %s %d (в каждом опросе %s), %s %d (в каждом опросе %s)"
          % (a["label"], a["throttled_max"],
             "ноль" if not a["throttled_any"] else "НЕ ноль",
             b["label"], b["throttled_max"],
             "ноль" if not b["throttled_any"] else "НЕ ноль"),
          "опросов: %s %d за %.0f с, %s %d за %.0f с" % (
              a["label"], a["samples"], a["seconds"],
              b["label"], b["samples"], b["seconds"]),
          "",
          "ЧИТАТЬ ТАК: правка полезна, только если ВЫРОС темп карточек. Рост числа",
          "воркеров сам по себе ничего не значит - 10.09 ферма на заниженной цене взяла",
          "сорок воркеров, ушла в своп и считала медленнее, чем двадцатью."]
    return chr(10).join(L) + chr(10)


def self_test():
    a = {"label": "A", "workers_median": 8, "workers_max": 8, "cards_per_hour": 96.0,
         "avail_gb_min": 143.0, "swap_mb_max": 0, "throttled_max": 0,
         "throttled_any": False, "samples": 30, "seconds": 1800.0}
    b = dict(a, label="B", workers_median=20, workers_max=21, cards_per_hour=240.0,
             avail_gb_min=88.0)
    txt = verdict(a, b)
    line = [x for x in txt.splitlines() if x.startswith("карточек в час")][0]
    assert "+150.0%" in line, line          # темп вырос в 2.5 раза
    # ПРИДУШЕННЫЕ НАЗЫВАЮТСЯ ВСЕГДА, даже когда их ноль: молчание об этом и есть
    # способ не заметить, что плотность куплена торможением.
    assert "ноль" in txt
    bad = dict(b, throttled_max=3, throttled_any=True)
    assert "НЕ ноль" in verdict(a, bad)
    # ТЕМП УПАЛ ПРИ БОЛЬШЕМ ЧИСЛЕ ВОРКЕРОВ - это своп, и вердикт обязан это показать,
    # а не порадоваться числу воркеров (инцидент 10.09).
    slow = dict(b, cards_per_hour=48.0)
    sline = [x for x in verdict(a, slow).splitlines()
             if x.startswith("карточек в час")][0]
    assert "-50.0%" in sline, sline
    # счётчик карточек не считает то, чего нет
    assert count_cards("NO_SUCH_CATALOG_*", time.time() - 10) == 0
    # РАЗБОР ЛОГА: активное окно от первого живого воркера до последнего прироста
    # карточек, а не вся длина наблюдения (иначе простой в конце наказывает лучшую руку)
    import tempfile
    fd, tmp = tempfile.mkstemp(suffix=".log", text=True)
    os.close(fd)
    io.open(tmp, "w", encoding="utf-8", newline=chr(10)).write(chr(10).join([
        "[A]     1 s: workers  0, throttled 0, scopes 0, cards 0, free 175 GB",
        "[A]    61 s: workers 12, throttled 0, scopes 12, cards 0, free 155 GB",
        "[A]   121 s: workers 12, throttled 1, scopes 12, cards 10, free 155 GB",
        "[A]   181 s: workers  0, throttled 0, scopes 0, cards 20, free 175 GB",
        "[A]   241 s: workers  0, throttled 0, scopes 0, cards 20, free 175 GB"]) + chr(10))
    r = from_log(tmp, "A")
    os.unlink(tmp)
    assert r["cards"] == 20 and r["workers_max"] == 12, r
    assert abs(r["seconds"] - (181 - 61)) < 1e-9, r["seconds"]
    assert abs(r["cards_per_hour"] - 20 * 3600.0 / 120.0) < 1e-6, r["cards_per_hour"]
    assert r["throttled_max"] == 1 and r["throttled_any"], r
    print("самопроверка t293_density_ab: OK")
    return 0


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--label", default="")
    ap.add_argument("--seconds", type=float, default=1800.0)
    ap.add_argument("--every", type=float, default=60.0)
    ap.add_argument("--glob", default="T260_DAILY_*")
    ap.add_argument("--verdict", nargs=2, metavar=("A", "B"))
    ap.add_argument("--from-log", nargs=2, metavar=("ЛОГ", "МЕТКА"),
                    help="восстановить наблюдение из лога опроса и записать сводку")
    ap.add_argument("--out", default=os.path.join(OUT, "T293_density_ab.txt"))
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args()
    if a.self_test:
        return self_test()
    if a.from_log:
        res = from_log(a.from_log[0], a.from_log[1])
        q = os.path.join(OUT, "T293_density_%s.json" % a.from_log[1])
        io.open(q, "w", encoding="utf-8", newline=chr(10)).write(
            json.dumps(res, ensure_ascii=False, indent=1))
        print("восстановлено из лога: воркеров медиана %s, максимум %d, карточек %d за "
              "%.0f с активного окна -> %.0f в час, придушено %d"
              % (res["workers_median"], res["workers_max"], res["cards"],
                 res["seconds"], res["cards_per_hour"], res["throttled_max"]))
        return 0
    if a.verdict:
        d = [json.load(io.open(os.path.join(OUT, "T293_density_%s.json" % x),
                               encoding="utf-8")) for x in a.verdict]
        txt = verdict(d[0], d[1])
        print(txt, end="")
        io.open(a.out, "w", encoding="utf-8", newline=chr(10)).write(txt)
        print("[T-293] report:", a.out)
        return 0
    if not a.label:
        ap.error("нужен --label, --verdict или --self-test")
    observe(a.label, a.seconds, a.glob, a.every)
    return 0


if __name__ == "__main__":
    sys.exit(main())
