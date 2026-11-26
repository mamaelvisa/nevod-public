# -*- coding: utf-8 -*-
"""Сторож кампании: прогресс, ЗАГРУЗКА фермы и смерть драйвера - одной строкой, редко.

ЗАЧЕМ (оператор, 12.09.2026): «ради всего святого, сооруди всё так, чтобы ферма нормально
догружалась - мы постоянно разбиваем лоб об прожорливый старт воркеров, поднимаем потолок
на воркера, а потом сутки наблюдаем недогруз 70%». Недогруз лечится в коде допуска (T-280),
но чтобы он не вернулся молча, за ним нужен ГЛАЗ, который говорит числом и редко.

ЧТО СТОРОЖ ГОВОРИТ, и только это:
* прогресс - раз в N новых карточек, вместе с темпом, числом воркеров и занятой памятью;
* НЕДОГРУЗ - когда воркеров мало, а очередь не пуста, и так держится несколько опросов
  подряд (одиночный провал это рождение или добор, а не беда);
* смерть драйвера - сразу;
* готовность - когда карточек столько, сколько обещано.

ЧЕГО СТОРОЖ НЕ ДЕЛАЕТ. Не лечит, не перезапускает и не гадает о причине: он называет
числа, по которым причина видна. И он НЕ ищет процессы подстрокой в своей же командной
строке - зовётся proc_alive, который исключает сам себя (урок 11.09, пять часов простоя).

    python -X utf8 scripts/campaign_watch.py --glob "run_catalog/T260_CENT_*_M24/*" \
        --total 1332 --driver t260_daily_runner --every 100
    python -X utf8 scripts/campaign_watch.py --self-test
"""
import argparse
import glob as globmod
import os
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

FARM_HOST = "worker@192.0.2.40"
KEY = os.path.join(os.path.expanduser("~"), ".ssh", "remote_ed25519")
KNOWN = os.path.join(os.path.expanduser("~"), ".ssh", "known_hosts")
#: столько опросов подряд с малой загрузкой - и это недогруз, а не рождение
UNDER_STREAK = 3
#: ниже этого сторож кричит: драйвер ест машину оператора (13.09: 60 потоков x 1 ГБ срезов)
LOCAL_RAM_ALARM_GB = 8.0


def local_avail_gb():
    try:
        import psutil
        return psutil.virtual_memory().available / 2.0 ** 30
    except Exception:                                     # noqa: BLE001
        return None


def farm_state() -> dict:
    """{workers, used_gb, avail_gb} фермы; пустой словарь, если не достучались."""
    cmd = ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=15",
           "-o", "UserKnownHostsFile=%s" % KNOWN, "-i", KEY, FARM_HOST,
           "pgrep -fc remote_worker; free -m | sed -n 2p"]
    try:
        out = subprocess.run(cmd, capture_output=True, text=True, timeout=60,
                             encoding="utf-8", errors="replace").stdout.split()
    except Exception:                                          # noqa: BLE001
        return {}
    try:
        workers = int(out[0])
        nums = [int(x) for x in out[1:] if x.isdigit()]
        return {"workers": workers,
                "used_gb": (nums[1] / 1024.0) if len(nums) > 1 else 0.0,
                "avail_gb": (nums[-1] / 1024.0) if nums else 0.0}
    except (ValueError, IndexError):
        return {"workers": 0}


def count(pattern: str) -> int:
    return len(globmod.glob(os.path.join(ROOT, pattern)))


def driver_alive(name: str) -> bool:
    """Через proc_alive: он исключает собственный процесс и вложенный опрос."""
    if not name:
        return True
    try:
        from proc_alive import alive
        return alive(name)
    except Exception:                                          # noqa: BLE001
        return True


def verdict(n: int, total: int, st: dict, low: int, streak: int) -> tuple:
    """(сообщение или None, новый счётчик недогруза). Чистая функция - её и проверяем."""
    w = int(st.get("workers") or 0)
    if n >= total > 0:
        return ("ГОТОВО: %d карточек из %d" % (n, total), 0)
    if w < low and n < total:
        streak += 1
        if streak >= UNDER_STREAK:
            return ("НЕДОГРУЗ: воркеров %d (порог %d), занято %.0f ГБ, доступно %.0f ГБ, "
                    "карточек %d из %d" % (w, low, st.get("used_gb") or 0,
                                           st.get("avail_gb") or 0, n, total), 0)
        return (None, streak)
    return (None, 0)


def self_test() -> int:
    # НЕДОГРУЗ объявляется не сразу: одиночный провал это рождение, а не беда
    m, s = verdict(10, 100, {"workers": 2}, 8, 0)
    assert m is None and s == 1, (m, s)
    m, s = verdict(10, 100, {"workers": 2}, 8, 1)
    assert m is None and s == 2
    m, s = verdict(10, 100, {"workers": 2}, 8, 2)
    assert m and m.startswith("НЕДОГРУЗ") and "воркеров 2" in m and s == 0, m
    # хорошая загрузка сбрасывает счётчик
    assert verdict(10, 100, {"workers": 20}, 8, 2) == (None, 0)
    # готовность важнее недогруза: в конце воркеров мало И ЭТО НОРМА
    m, _s = verdict(100, 100, {"workers": 0}, 8, 9)
    assert m and m.startswith("ГОТОВО"), m
    # без цели не выдумываем готовность
    assert verdict(10, 0, {"workers": 20}, 8, 0)[0] is None
    print("самопроверка campaign_watch: OK")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--glob", required=False, default="")
    ap.add_argument("--total", type=int, default=0)
    ap.add_argument("--driver", default="")
    ap.add_argument("--every", type=int, default=100, help="шаг отчёта о прогрессе")
    ap.add_argument("--low", type=int, default=8, help="ниже этого числа воркеров - недогруз")
    ap.add_argument("--poll", type=int, default=300)
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args()
    if a.self_test:
        return self_test()
    if not a.glob:
        ap.error("нужен --glob")
    prev, t0, streak = count(a.glob), time.time(), 0
    print("сторож кампании: %d карточек из %d, порог недогруза %d воркеров"
          % (prev, a.total, a.low), flush=True)
    while True:
        time.sleep(a.poll)
        n = count(a.glob)
        st = farm_state()
        if not driver_alive(a.driver):
            print("ДРАЙВЕР УПАЛ ИЛИ ЗАКОНЧИЛ: карточек %d из %d" % (n, a.total), flush=True)
            return 0
        la = local_avail_gb()
        if la is not None and la < LOCAL_RAM_ALARM_GB:
            print("ТРЕВОГА: на ЛОКАЛЬНОЙ машине свободно %.1f ГБ - драйвер ест машину "
                  "оператора (13.09: 60 потоков резали срезы по 1 ГБ, машина легла)" % la,
                  flush=True)
        msg, streak = verdict(n, a.total, st, a.low, streak)
        if msg:
            print(msg, flush=True)
            if msg.startswith("ГОТОВО"):
                return 0
        if n - prev >= a.every:
            rate = (n - prev) / max(1e-9, (time.time() - t0) / 3600.0)
            left = (a.total - n) / rate if rate > 0 else 0
            print("кампания: %d из %d (%d%%), %.0f карточек в час, осталось ~%.1f ч; "
                  "воркеров %d, занято %.0f ГБ; локально свободно %s ГБ"
                  % (n, a.total, 100 * n // max(1, a.total), rate, left,
                     st.get("workers") or 0, st.get("used_gb") or 0,
                     "?" if la is None else "%.0f" % la), flush=True)
            prev, t0 = n, time.time()


if __name__ == "__main__":
    sys.exit(main())
