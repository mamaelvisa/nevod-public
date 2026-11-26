# -*- coding: utf-8 -*-
"""T-003: сколько памяти ДЕЙСТВИТЕЛЬНО стоит ещё один воркер фермы.

ПОЧЕМУ RSS НЕ ГОДИТСЯ, И ПОЧЕМУ ЭТО НЕ ПРИДИРКА. Воркер читает тики через
mmap (`tick_cache.load_or_fetch_mmap`), то есть резидентные страницы файла
попадают в его RSS - и в RSS каждого соседа, читающего тот же файл. Физически
страница ОДНА. Ширина фермы считается по оценке «памяти на воркера»
(batch_runner.memory_worker_cap), и если эта оценка снята с RSS, она умножает
общие страницы на число воркеров и занижает ширину тем сильнее, чем больше
воркеров. Обратная ошибка тоже возможна и опаснее: занизить ЧАСТНУЮ часть и
получить своп, как 14.08.

ЧТО МЕРИТСЯ. Одно и то же задание запускается ЛЕСТНИЦЕЙ - сначала K1 воркеров
одновременно, потом K2, - и на каждой ступени пишутся три величины:

    RSS   сумма по детям           - то, во что верит нынешняя модель
    PSS   сумма по детям           - честная доля общих страниц (только Linux)
    USS   сумма по детям           - строго частное, ничего общего
    SYS   used по системе          - земля, включая страничный кэш

Ответ, ради которого всё: ПРЕДЕЛЬНАЯ цена воркера = (SYS на ступени K2 - SYS
на ступени K1) / (K2 - K1). Именно её надо ставить в --mem-per-worker-mb, а не
пик RSS одиночного прогона.

ЧИСЛО ПРИНАДЛЕЖИТ ЗАДАНИЮ, А НЕ ПРОЕКТУ. Расход воркера зависит от тикера и
от настроек бота: плотная сетка держит больше открытых колен и больше
сегментов, широкое окно - больше тиков. Универсальной цифры «памяти на
воркера» не существует, и попытки её назначить уже стоили этому проекту и
свопа (14.08), и вдвое недогруженной фермы. Поэтому вывод здесь ВСЕГДА
подписан символом, окном и конфигом, а --mem-per-worker-mb остаётся
пер-вызывающим ключом, а не глобальной константой.

ЗАПУСКАТЬ НА ТОЙ МАШИНЕ, ЧЬЮ ШИРИНУ СЧИТАЕМ. Числа не переносятся между
коробками: у них разный кэш, разный диск и разный объём памяти под страничный
кэш. На FARMNODE - через ssh, кэш лежит в /data/tick_cache.

    python -X utf8 scripts/t003_worker_memory.py CFG.json EURUSD 2023-01-01 2024-01-01 \\
        --steps 1,3 --cache-dir /data/tick_cache -- --enable-swap --enable-commission

Всё после `--` уходит воркеру дословно.
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time

import psutil

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _sample(children: list[psutil.Process]) -> dict:
    """Одна выборка по живым детям. PSS есть только на Linux; там, где его
    нет, поле остаётся None - и это ГОВОРИТСЯ, а не подменяется RSS."""
    rss = uss = pss = 0.0
    alive = 0
    for p in children:
        try:
            rss += p.memory_info().rss / 1e6
            alive += 1
            try:
                fi = p.memory_full_info()
                uss += getattr(fi, "uss", 0) / 1e6
                if hasattr(fi, "pss"):
                    pss += fi.pss / 1e6
                else:
                    pss = float("nan")
            except (psutil.AccessDenied, OSError):
                uss = pss = float("nan")
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            continue
    vm = psutil.virtual_memory()
    return {"alive": alive, "rss": rss, "uss": uss, "pss": pss,
            "sys_used": (vm.total - vm.available) / 1e6,
            "cached": getattr(vm, "cached", 0) / 1e6}


def run_step(k: int, cmd: list[str], quiet: bool, interval: float = 0.2) -> dict:
    """K воркеров одновременно, до полного завершения всех.

    ТРИ ПОПРАВКИ, БЕЗ КОТОРЫХ ПЕРВЫЙ ЗАМЕР 17.08 ДАЛ БЕССМЫСЛИЦУ (предельная
    цена воркера вышла ОТРИЦАТЕЛЬНОЙ, -144 МБ, то есть четверо якобы дешевле
    одного):

    1. ПИК СЧИТАЕТСЯ ТОЛЬКО ПОКА ЖИВЫ ВСЕ K. Воркеры кончают не одновременно;
       сумма по «сколько осталось» - это пик другого, меньшего опыта, и он
       систематически ниже. Отдельно печатается, какую долю прогона все K
       действительно шли вместе: если она мала, ступень нерепрезентативна, и
       об этом надо знать, а не усреднять молча.
    2. БАЗА СНИМАЕТСЯ ПЕРЕД КАЖДОЙ СТУПЕНЬЮ. `sys_used` плывёт вместе со
       страничным кэшем, поэтому сравнивать абсолютные значения разных
       ступеней нельзя - только прирост над своей базой.
    3. ВЫБОРКА 0.2 с ВМЕСТО 1 с. Пик живёт в короткой фазе подготовки; при
       секундной выборке его просто не видно.

    Главная величина отсюда - сумма USS, пока живы все K. USS строго частная,
    ничего общего в неё не входит, поэтому она складывается честно и НЕ
    зависит от того, сколько страниц кэша оказалось отображено."""
    settle = _sample([])
    time.sleep(2.0)
    base = _sample([])
    base_used = min(settle["sys_used"], base["sys_used"])
    # Вывод воркера НЕ выбрасывается (17.08: золотой замер на 3.5 годах
    # «дал» 9 966 МБ на воркера, и только прямой перезапуск показал, что
    # прогон падал на CacheMiss по ЧАСОВЫМ БАРАМ - тики в кэше были, баров
    # не было. С DEVNULL отказ был виден только как код возврата, то есть
    # число выглядело результатом. Молчащий отказ дороже любого объёма логов.)
    logdir = os.path.join(ROOT, "scratch", "t003", "worker_logs")
    os.makedirs(logdir, exist_ok=True)
    logs = [os.path.join(logdir, f"k{k}_{i}.log") for i in range(k)]
    handles = [open(p, "w", encoding="utf-8", errors="replace") for p in logs]
    procs = [subprocess.Popen(cmd, cwd=ROOT, stdout=h, stderr=subprocess.STDOUT)
             for h in handles]
    children = [psutil.Process(p.pid) for p in procs]
    t0 = time.time()
    peak = {"rss": 0.0, "uss": 0.0, "pss": 0.0, "sys_used": 0.0}
    all_alive_s = 0.0
    last = 0.0
    try:
        while any(p.poll() is None for p in procs):
            s = _sample(children)
            if s["alive"] == k:                   # см. поправку 1
                all_alive_s += interval
                for key in peak:
                    v = s[key]
                    if v == v and v > peak[key]:  # v == v отсекает nan
                        peak[key] = v
            t = time.time() - t0
            if not quiet and t - last >= 15.0:
                print(f"   t={t:6.0f}s живых {s['alive']}/{k}  RSS {s['rss']:8.0f}  "
                      f"PSS {s['pss']:8.0f}  USS {s['uss']:8.0f}  SYS {s['sys_used']:9.0f} МБ",
                      flush=True)
                last = t
            time.sleep(interval)
    finally:
        for p in procs:
            if p.poll() is None:
                p.kill()
        for h in handles:
            h.close()
    peak["seconds"] = time.time() - t0
    peak["all_alive_s"] = all_alive_s
    peak["base_used"] = base_used
    peak["sys_delta"] = peak["sys_used"] - base_used
    peak["workers"] = k
    peak["rc"] = [p.returncode for p in procs]
    peak["logs"] = logs
    return peak


def _print_failure(r: dict, lines: int = 6) -> None:
    """Хвост первого упавшего воркера - чтобы отказ был ЧИТАЕМ, а не только
    посчитан. Печатается сразу под ступенью, до всяких таблиц."""
    for path, rc in zip(r.get("logs", []), r["rc"]):
        if rc in (0, None):
            continue
        try:
            with open(path, encoding="utf-8", errors="replace") as f:
                tail = [ln.rstrip() for ln in f if ln.strip()][-lines:]
        except OSError:
            tail = ["(лог не прочитан)"]
        print(f"   вывод упавшего воркера ({os.path.basename(path)}):")
        for ln in tail:
            print(f"     {ln[:160]}")
        return


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("config_path")
    ap.add_argument("symbol")
    ap.add_argument("date_from")
    ap.add_argument("date_to")
    ap.add_argument("--steps", default="1,3",
                    help="размеры ступеней через запятую, по возрастанию (по умолчанию 1,3)")
    ap.add_argument("--cache-dir", default=None)
    ap.add_argument("--grace-period-days", type=int, default=21)
    ap.add_argument("--out", default=None, help="куда положить json с числами")
    ap.add_argument("--quiet", action="store_true")
    a, extra = ap.parse_known_args()
    # Флаги воркера идут после `--`; argparse с nargs="*" их не берёт -
    # первый же `--enable-swap` он считает своим неизвестным ключом.
    worker_flags = [x for x in extra if x != "--"]

    steps = [int(x) for x in a.steps.split(",") if x.strip()]
    if sorted(steps) != steps or steps[0] < 1:
        raise SystemExit("--steps должны идти НЕ УБЫВАЯ и начинаться не ниже 1")
    # Повтор разрешён намеренно: `--steps 1,1,3` - это контроль на тёплый
    # страничный кэш. Первый прогон читает parquet с диска, второй уже из
    # памяти, и разница между двумя ОДИНАКОВЫМИ ступенями отделяет цену
    # холодного чтения от цены самой работы движка. Без этого контроля
    # лестница меряет не число воркеров, а температуру кэша (17.08: замер
    # 1 -> 3 дал предельную цену МИНУС 735 МБ ровно по этой причине).

    base = [sys.executable, "-X", "utf8", "-m", "python_bridge.remote.remote_worker",
            a.config_path, a.symbol, a.date_from, a.date_to,
            "--grace-period-days", str(a.grace_period_days)]
    if a.cache_dir:
        base += ["--cache-dir", a.cache_dir]
    base += worker_flags

    vm = psutil.virtual_memory()
    print(f"машина: память {vm.total / 1e9:.1f} ГБ, ядер {psutil.cpu_count()}")
    print(f"задание: {a.symbol} {a.date_from}..{a.date_to}")
    print(f"команда: {' '.join(base)}\n")

    results = []
    for k in steps:
        print(f"=== ступень {k} воркеров ===", flush=True)
        r = run_step(k, base, a.quiet)
        failed = any(rc not in (0, None) for rc in r["rc"])
        if failed:
            print(f"   ВНИМАНИЕ: коды возврата {r['rc']} - ступень считать нельзя")
            _print_failure(r)
        r["failed"] = failed
        results.append(r)
        share = 100.0 * r["all_alive_s"] / max(r["seconds"], 1e-9)
        print(f"   пики (пока живы все {k}): RSS {r['rss']:.0f}  PSS {r['pss']:.0f}  "
              f"USS {r['uss']:.0f} МБ")
        print(f"   SYS {r['sys_used']:.0f} над базой {r['base_used']:.0f} = "
              f"+{r['sys_delta']:.0f} МБ;  {r['seconds']:.0f} с, "
              f"вместе шли {share:.0f}% времени", flush=True)
        if share < 50.0 and k > 1:
            print("   ВНИМАНИЕ: вместе они шли меньше половины прогона - "
                  "ступень нерепрезентативна, окно надо брать длиннее\n")
        else:
            print()

    print("=" * 74)
    print(f"{'воркеров':>9}{'USS/шт':>10}{'PSS/шт':>10}{'RSS/шт':>10}"
          f"{'SYS прирост':>13}{'вместе':>9}{'сек':>7}")
    for r in results:
        k = r["workers"]
        share = 100.0 * r["all_alive_s"] / max(r["seconds"], 1e-9)
        mark = "  УПАЛА" if r.get("failed") else ""
        print(f"{k:>9}{r['uss'] / k:>10.0f}{r['pss'] / k:>10.0f}{r['rss'] / k:>10.0f}"
              f"{r['sys_delta']:>13.0f}{share:>8.0f}%{r['seconds']:>7.0f}{mark}")

    # Из вывода исключается ПЕРВАЯ ступень своего размера, если такой размер
    # встречается дважды: она снята на холодном кэше и сравнивать её с
    # тёплыми нельзя.
    counts: dict[int, int] = {}
    for r in results:
        counts[r["workers"]] = counts.get(r["workers"], 0) + 1
    dropped: set[int] = set()
    cold_skipped = []
    trimmed = []
    for r in results:
        k = r["workers"]
        if counts[k] > 1 and k not in dropped:
            dropped.add(k)          # ТОЛЬКО первое вхождение - оно холодное
            cold_skipped.append(r)
            continue
        trimmed.append(r)
    if cold_skipped:
        print(f"ступеней снято на ХОЛОДНОМ кэше и исключено из вывода: "
              f"{[r['workers'] for r in cold_skipped]}")
    usable = [r for r in trimmed
              if not r.get("failed")
              and (r["workers"] == 1
                   or r["all_alive_s"] / max(r["seconds"], 1e-9) >= 0.5)]
    print()
    if len(usable) < len(results):
        print(f"ступеней отброшено как нерепрезентативные: "
              f"{len(results) - len(usable)}")
    if len(usable) >= 2:
        a0, b0 = usable[0], usable[-1]
        dk = b0["workers"] - a0["workers"]
        # По USS - строго частной памяти. Она складывается честно, поэтому
        # прирост суммы USS на воркера и есть цена ещё одного слота.
        marg_uss = (b0["uss"] - a0["uss"]) / dk
        marg_sys = (b0["sys_delta"] - a0["sys_delta"]) / dk
        print(f"ПРЕДЕЛЬНАЯ ЦЕНА ВОРКЕРА, ступени {a0['workers']} -> {b0['workers']}:")
        print(f"   по частной памяти (USS):  {marg_uss:>8.0f} МБ   <- это в --mem-per-worker-mb")
        print(f"   по системе (сверка):      {marg_sys:>8.0f} МБ")
        solo = results[0]["rss"] / results[0]["workers"]
        print(f"   пик RSS одиночного:       {solo:>8.0f} МБ")
        if marg_uss > 0:
            print(f"   RSS завышает в {solo / marg_uss:.2f} раза")
        if marg_sys > 0 and abs(marg_sys - marg_uss) > 0.35 * max(marg_uss, 1.0):
            print("   РАСХОЖДЕНИЕ ДВУХ СПОСОБОВ БОЛЬШЕ ТРЕТИ - верить нельзя ни одному,")
            print("   на машине шло что-то ещё либо окно слишком короткое.")
    else:
        print("СТУПЕНЕЙ ДЛЯ ВЫВОДА НЕ ХВАТИЛО - предельную цену не считаю.")
    print()
    print(f"Число относится к ЭТОМУ заданию: {a.symbol} {a.date_from}..{a.date_to}, "
          f"конфиг {os.path.basename(a.config_path)}.\nНа другом тикере, другой "
          "геометрии и другом окне оно будет другим.")

    if a.out:
        with open(a.out, "w", encoding="utf-8") as f:
            json.dump({"steps": results, "symbol": a.symbol,
                       "window": [a.date_from, a.date_to]}, f, ensure_ascii=False, indent=1)
        print(f"\nчисла записаны: {a.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
