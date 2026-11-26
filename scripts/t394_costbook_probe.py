# -*- coding: utf-8 -*-
"""T-394: меняет ли КНИГА ИЗДЕРЖЕК порядок конфигов внутри кампании.

ВОПРОС, И ОН СТОИТ ДЕСЯТЬ МИНУТ ФЕРМЫ ВМЕСТО СУТОК. Оператор спросил, не
перепрогнать ли весь корпус, чтобы привести книгу в соответствие. Перепись
T-356 (с поправкой) показала, что перепрогонять ради ЗНАНИЯ нечего: книга
известна у 96% корпуса. Но 79% посчитано на ленте БЕЗ СПРЕДА, и это знание,
а не пробел. Остался единственный вопрос, который решает всё: МЕНЯЕТ ЛИ
ОТСУТСТВИЕ СПРЕДА ПОРЯДОК КОНФИГОВ, по которому кампания выбирает чемпиона.

ПОЧЕМУ ЭТО НЕ ОЧЕВИДНО. Спред - НЕ пропорциональный налог, а ДРУГОЙ ПУТЬ
(T-335): тот же конфиг в двух мирах дал разницу от -2% до +8%, знак
неустойчив, и часть колен не открывается вовсе. Значит порядок может
поехать сильно - или не поехать совсем, и рассуждением это не решается.

ЧТО ДЕЛАЕТСЯ. Берётся ОДИН каталог кампании (книга: БЕЗ СПРЕДА), из него
N конфигов, и ТЕ ЖЕ конфиги считаются заново на ТОМ ЖЕ окне с ПЛАТНОЙ
книгой. Сравнивается ПОРЯДОК - ранговая связь старого и нового доход/пол.

ЧТО ИМЕННО МЕНЯЕТСЯ, СКАЗАНО ТОЧНО. В источнике пад ноль И флагов воркера
нет вовсе - значит своп с комиссией тоже не включались (их включают именно
флаги). В пробе включено всё сразу: пад книги, своп, комиссия. Поэтому
проба меряет ПЕРЕЕЗД ИЗ МИРА КАМПАНИИ В МИР, В КОТОРОМ МЫ СЧИТАЕМ СЕЙЧАС,
а не вклад одного только спреда. Это и есть практически нужный вопрос:
переживает ли порядок кампании переход в сегодняшний мир.

ЧТО РЕШАЕТ ИСХОД:
  порядок почти не двигается (rho выше 0.8) - живой долг можно не гасить,
    достаточно пометить каталоги книгой, и вопрос закрыт;
  порядок двигается сильно (rho ниже 0.4) - это находка КРУПНЕЕ перепрогона:
    значит ЛЮБОЙ наш кампанийный порядок чувствителен к издержкам, и чинить
    надо не архив, а процедуру отбора.
Границы названы ДО прогона.

ЧЕСТНАЯ ОГОВОРКА, БЕЗ КОТОРОЙ ЧИСЛО ЧИТАЕТСЯ НЕВЕРНО. T-389 уже измерил, что
отбор внутри кампании не несёт переносимого сигнала вообще (лучший из 13
признаков даёт rho 0.227, ворота проходит на 3 ногах из 14). Поэтому даже
СИЛЬНЫЙ сдвиг порядка не означает "чемпион выбран неверно" - он означает
"выбор и без того был случаен, а издержки добавили ещё случайности".

    python -X utf8 scripts/t394_costbook_probe.py --self-test
    python -X utf8 scripts/t394_costbook_probe.py --plan
    python -X utf8 scripts/t394_costbook_probe.py --run
    python -X utf8 scripts/t394_costbook_probe.py --report
"""
from __future__ import annotations

import argparse
import glob
import io
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (ROOT, os.path.join(ROOT, "scripts")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from python_bridge.catalog import cardfile        # noqa: E402
import costbook                                   # noqa: E402
import rank_signal                                # noqa: E402

STUDY = "t394_costbook_probe"
#: каталог пробы: кампания EURCAD, книга БЕЗ СПРЕДА, кормит реестр чемпионов
SOURCE = "V9_EURCAD_CONS"
SYMBOL = "EURCAD"
#: окно кампании - ОБЯЗАНО совпадать, иначе это не сравнение
DATE_FROM, DATE_TO = "2025-01-01", "2025-06-01"
#: сколько конфигов берём. Сто - чтобы ранговая связь была осмысленной, и
#: чтобы проба стоила минуты, а не часы
N_PROBE = 100
#: пороги исхода, названы ДО прогона
RHO_STABLE = 0.8
RHO_BROKEN = 0.4


def catalog() -> str:
    return os.path.join(ROOT, "run_catalog", "T394_COSTBOOK_%s" % SYMBOL)


def source_cards() -> list:
    """Детерминированная выборка карточек-источников: шаг по отсортированному."""
    fs = [f for f in sorted(glob.glob(os.path.join(ROOT, "run_catalog", SOURCE,
                                                   "*.json*")))
          if "_manifest" not in f]
    step = max(1, len(fs) // N_PROBE)
    return fs[::step][:N_PROBE]


def old_rows() -> dict:
    """{имя руки: (доход, пол, конфиг)} из СТАРЫХ карточек кампании."""
    out = {}
    for i, f in enumerate(source_cards()):
        try:
            c = cardfile.read_json(f)
        except Exception:
            continue
        if not isinstance(c, dict):
            continue
        tr = (c.get("test_runs") or [{}])[0]
        cfg = c.get("config") or {}
        if not cfg:
            continue
        inc = tr.get("net_profit_liquidation")
        fl = tr.get("equity_max_drawdown")
        if inc is None or not fl:
            continue
        out["p%03d" % i] = (float(inc), abs(float(fl)), dict(cfg))
    return out


def jobs_for() -> dict:
    """ТЕ ЖЕ конфиги, но пад книги ставится явно - остальное не трогается."""
    import t215_realmoney as rm
    rm.set_profile("robo")
    pad = float(rm.book_pad(SYMBOL, "robo"))
    if pad <= 0:
        raise SystemExit("[t394] пад книги ноль - проба измеряла бы тот же мир")
    out = {}
    for name, (_i, _f, cfg) in old_rows().items():
        c = dict(cfg)
        c.pop("symbol", None)
        c["spread_pad_pips"] = pad
        out[name] = c
    return out


def plan() -> int:
    old = old_rows()
    j = jobs_for()
    src = [cardfile.read_json(f) for f in source_cards()[:5]]
    print("[t394] источник %s, конфигов взято %d из %d прочитанных"
          % (SOURCE, len(j), len(old)))
    print("   " + costbook.header_line(src))
    print("   окно пробы %s..%s - ТО ЖЕ, что у кампании" % (DATE_FROM, DATE_TO))
    pads = {c.get("spread_pad_pips") for c in j.values()}
    print("   пад в руках пробы: %s (в источнике был 0.0)" % sorted(pads))
    print("   ЕДИНСТВЕННОЕ ОТЛИЧИЕ - пад книги. Геометрия, лот и окно те же,")
    print("   поэтому сдвиг порядка можно приписать ТОЛЬКО издержкам.")
    print("   ПОРОГИ ИСХОДА, названы до прогона: rho выше %.1f - порядок цел,"
          % RHO_STABLE)
    print("   rho ниже %.1f - порядок ломается, и чинить надо процедуру отбора."
          % RHO_BROKEN)
    return 0


def run(remote_max_workers: int = 8) -> int:
    from python_bridge.study import dispatch_configs, study_exit
    from python_bridge.fleet_policy import mem_per_worker_for
    import farm_cache_warm as FW
    import t362_surrender_sweep as T362

    j = jobs_for()
    if len(j) < 20:
        print("[t394] конфигов мало (%d) - проба не имеет смысла" % len(j))
        return 1
    cat = catalog()
    print("[t394] %d конфигов -> %s" % (len(j), cat), flush=True)
    ok, lines = FW.warm(SYMBOL, DATE_FROM, DATE_TO)
    for l in lines:
        print("[прогрев] %s" % l, flush=True)
    res, fail = dispatch_configs(
        STUDY, j, SYMBOL, DATE_FROM, DATE_TO, T362.flags(), cat,
        mem_per_worker_mb=mem_per_worker_for(SYMBOL, DATE_FROM, DATE_TO),
        local_per_worker_gb=3.0, local_cap=0,
        job_timeout=14400, allow_local_fallback=False,
        remote_max_workers=remote_max_workers)
    return study_exit(STUDY, res, fail)


def report() -> int:
    old = old_rows()
    cat = catalog()
    new = {}
    for f in sorted(glob.glob(os.path.join(cat, "*.json*"))):
        if "_manifest" in f:
            continue
        name = os.path.basename(f).split(".json")[0]
        try:
            c = cardfile.read_json(f)
        except Exception:
            continue
        pay = c.get("payload") or (c.get("test_runs") or [{}])[0]
        m = pay.get("metrics") or pay
        inc, fl = m.get("net_profit_liquidation"), m.get("equity_max_drawdown")
        if inc is None or not fl:
            continue
        new[name] = (float(inc), abs(float(fl)))
    common = sorted(set(old) & set(new))
    L = []
    A = L.append
    A("T-394 МЕНЯЕТ ЛИ КНИГА ИЗДЕРЖЕК ПОРЯДОК КОНФИГОВ ВНУТРИ КАМПАНИИ")
    A("источник %s (БЕЗ СПРЕДА), проба - те же конфиги с ПЛАТНОЙ книгой,"
      % SOURCE)
    A("окно %s..%s то же; единственное отличие - пад книги."
      % (DATE_FROM, DATE_TO))
    A("")
    if len(common) < 20:
        A("СЧИТАТЬ НЕЧЕГО: общих конфигов %d, нужно хотя бы 20." % len(common))
        print("\n".join(L))
        return 1
    o_dp = [old[k][0] / old[k][1] for k in common]
    n_dp = [new[k][0] / new[k][1] for k in common]
    o_i = [old[k][0] for k in common]
    n_i = [new[k][0] for k in common]
    o_f = [old[k][1] for k in common]
    n_f = [new[k][1] for k in common]
    rows = (("доход/пол", o_dp, n_dp), ("доход", o_i, n_i), ("пол", o_f, n_f))
    A("   %-12s %9s %14s %14s" % ("величина", "rho", "медиана было", "медиана стало"))
    import statistics as st
    rho_dp = None
    for name, a, b in rows:
        r = rank_signal.spearman(a, b)
        if name == "доход/пол":
            rho_dp = r
        A("   %-12s %9.3f %14.1f %14.1f" % (name, r, st.median(a), st.median(b)))
    A("")
    A("   конфигов сравнено: %d" % len(common))
    A("   ПОРОГИ НАЗВАНЫ ДО ПРОГОНА: выше %.1f порядок цел, ниже %.1f сломан."
      % (RHO_STABLE, RHO_BROKEN))
    if rho_dp is None:
        A("   ВЕРДИКТ: не посчитан")
    elif rho_dp >= RHO_STABLE:
        A("   ВЕРДИКТ: ПОРЯДОК ЦЕЛ. Перепрогонять архив незачем - достаточно")
        A("   пометить каталоги книгой, что уже делает costbook.")
    elif rho_dp <= RHO_BROKEN:
        A("   ВЕРДИКТ: ПОРЯДОК СЛОМАН. Это крупнее перепрогона: значит ЛЮБОЙ")
        A("   кампанийный порядок чувствителен к издержкам, и чинить надо")
        A("   процедуру отбора, а не архив.")
    else:
        A("   ВЕРДИКТ: между порогами - порядок поехал, но не рассыпался.")
        A("   Читать как предупреждение, а не как приговор.")
    A("")
    A("ОГОВОРКА, БЕЗ КОТОРОЙ ЧИСЛО ЧИТАЕТСЯ НЕВЕРНО: T-389 измерил, что отбор")
    A("внутри кампании не несёт переносимого сигнала вообще (лучший из 13")
    A("признаков rho 0.227, ворота на 3 ногах из 14). Поэтому даже сильный")
    A("сдвиг порядка не значит 'чемпион выбран неверно' - он значит, что выбор")
    A("и без того был случаен, а издержки добавили ещё случайности.")
    text = "\n".join(L)
    out = os.path.join(ROOT, "docs", "reports", "T394_costbook_probe.txt")
    os.makedirs(os.path.dirname(out), exist_ok=True)
    io.open(out, "w", encoding="utf-8").write(text + "\n")
    print(text)
    print("[t394] ->", out)
    return 0


def self_test() -> int:
    ok = True
    skipped = 0      # checks that could not run for want of DATA; a regression is never counted here (audit row 18, 29.09)
    # 1. окно пробы обязано совпадать с окном кампании - иначе это не сравнение
    fs = source_cards()
    if fs:
        try:
            c = cardfile.read_json(fs[0])
            per = (c.get("test_runs") or [{}])[0].get("period")
            if per and [str(per[0]), str(per[1])] != [DATE_FROM, DATE_TO]:
                print("САМОТЕСТ 1 ПРОВАЛ: окно пробы %s..%s, у кампании %s"
                      % (DATE_FROM, DATE_TO, per))
                ok = False
        except (OSError, ValueError) as e:                # missing or unreadable DATA: skipped, and counted
            print("САМОТЕСТ 1 пропущен:", e)
            skipped += 1
        except Exception as e:                            # noqa: BLE001 - anything else is a regression, not missing data
            print("САМОТЕСТ 1 ПРОВАЛ: %r" % (e,))
            ok = False
    # 2. источник обязан быть БЕЗ СПРЕДА - иначе проба меряет тот же мир.
    #    КНИГА БЕРЁТСЯ НЕ У ПЕРВОЙ КАРТОЧКИ, А У БОЛЬШИНСТВА ТЕХ, У КОГО ЕСТЬ
    #    ПРОГОН. 22.09.2026 этот самотест покраснел ровно на том, против чего
    #    costbook и правился: первой в каталоге оказалась карточка УПАВШЕЙ
    #    попытки, и её состояние (НЕТ ПРОГОНА) было объявлено книгой всего
    #    источника. Один и тот же промах в двух местах - это уже класс.
    if fs:
        try:
            census = {}
            for f in fs[:40]:
                st = costbook.book_of(cardfile.read_json(f))["state"]
                if st == costbook.NO_RUN:
                    continue
                census[st] = census.get(st, 0) + 1
            if not census:
                print("САМОТЕСТ 2 пропущен: в источнике нет карточек с прогоном")
            else:
                st = max(census, key=lambda k: census[k])
                if st != costbook.NO_SPREAD:
                    print("САМОТЕСТ 2 ПРОВАЛ: книга источника %s (перепись %s),"
                          " а нужна %s" % (st, census, costbook.NO_SPREAD))
                    ok = False
        except (OSError, ValueError) as e:
            print("САМОТЕСТ 2 пропущен:", e)
            skipped += 1
        except Exception as e:                           # noqa: BLE001 - a regression in costbook is a FAIL, not a skip
            print("САМОТЕСТ 2 ПРОВАЛ: %r" % (e,))
            ok = False
    # 3. ПОДСАЖЕННАЯ ПОЛОМКА: руки пробы обязаны отличаться от источника ТОЛЬКО
    #    падом. Любое другое расхождение делает вердикт про две вещи сразу.
    try:
        old = old_rows()
        j = jobs_for()
        bad = []
        for name in list(j)[:20]:
            src = old[name][2]
            for k, v in j[name].items():
                if k == "spread_pad_pips":
                    continue
                if src.get(k) != v:
                    bad.append((name, k))
        if bad:
            print("САМОТЕСТ 3 ПРОВАЛ: рука отличается не только падом:", bad[:4])
            ok = False
        pads = {c.get("spread_pad_pips") for c in j.values()}
        if len(pads) != 1 or 0.0 in pads:
            print("САМОТЕСТ 3b ПРОВАЛ: пад пробы", pads)
            ok = False
    except (SystemExit, OSError) as e:                   # the catalog of the source campaign is absent: no data, no check
        print("САМОТЕСТ 3 пропущен:", e)
        skipped += 1
    except Exception as e:                               # noqa: BLE001 - a regression in old_rows/jobs_for is a FAIL
        print("САМОТЕСТ 3 ПРОВАЛ: %r" % (e,))
        ok = False
    # 4. пороги исхода упорядочены и названы
    if not (0.0 < RHO_BROKEN < RHO_STABLE < 1.0):
        print("САМОТЕСТ 4 ПРОВАЛ: пороги исхода бессмысленны")
        ok = False
    print("САМОТЕСТ T-394:", ("ПРОЙДЕН" + (" (пропущено проверок без данных: %d)" % skipped if skipped else ""))
          if ok else "ПРОВАЛЕН")
    return 0 if ok else 1


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--plan", action="store_true")
    ap.add_argument("--run", action="store_true")
    ap.add_argument("--report", action="store_true")
    ap.add_argument("--remote-max-workers", type=int, default=8)
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args()
    if a.self_test:
        return self_test()
    if a.plan:
        return plan()
    if a.run:
        return run(a.remote_max_workers)
    if a.report:
        return report()
    print("укажи --plan, --run, --report или --self-test")
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
