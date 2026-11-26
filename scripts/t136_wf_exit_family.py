#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""T-136: walk-forward of the exit-rule family - cm2 and k13+cm2 vs bare champions.

WHY. Everything the night of 23.08 learned about the exit-rule family
(T-131/132/133/134/135) is IN-SAMPLE on champions that saw their quarters.
The real-money bar (docs/FINDINGS.md) demands walk-forward (item 3) and
IS->OOS transfer above the 0.21-0.34 noise floor (item 4). The sample is
already paid for: eight FX walk-forward campaigns, 9/10 folds each - 72
folds, six symbols, every champion card on disk, deposit 10000.

The catalog is_recf numbers were computed on the per-side path and are NOT
comparable to lever runs (config_ab's interleaved lesson), so the bare
champion is recomputed as its own arm on the same interleaved path as the
levers - both legs of every fold.

PREDICTION, WRITTEN BEFORE THE RUN (mirrors docs/tasks.yaml T-136):
  1. the insurance signature survives OOS: cm2 cuts hang folds and improves
     income/floor at 6+/8 campaigns, paying a paired median <= 0;
  2. k13_cm2 holds both coordinates: hangs <= cm2's at comparable
     income/floor - as in-sample (T-135);
  3. the levers do NOT improve wf_efficiency: |wf_eff(arm) - wf_eff(base_il)|
     < 0.1 at 6+/8 campaigns, and no campaign crosses the 0.21-0.34 noise
     floor upward on the lever alone (the lever is not optimized per fold,
     so optimization transfer is not its coordinate);
  4. the recomputed interleaved base diverges from the published per-side
     wf_efficiency numbers - direction not predicted (path sensitivity,
     a by-product measurement).

    python -X utf8 scripts/t136_wf_exit_family.py --plan
    python -X utf8 scripts/t136_wf_exit_family.py --mini
    python -X utf8 scripts/t136_wf_exit_family.py --remote
    python -X utf8 scripts/t136_wf_exit_family.py --remote --sequential
    python -X utf8 scripts/t136_wf_exit_family.py --judge
    python -X utf8 scripts/t136_wf_exit_family.py --self-test

T-226 п.4 (06.09.2026): --remote с ДВУМЯ и более кампаниями подаёт их ноги
одной пачкой (run_remote_multi) - хвостом прогона становится одна нога
последней кампании, а не сумма хвостов всех восьми. --sequential возвращает
прежнюю подачу по одной кампании.
"""
from __future__ import annotations

import argparse
import contextlib
import json
import os
import statistics as stats
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import config_ab as cab  # noqa: E402  payload_row/_worker_flags stay canonical

DEPOSIT = 10000.0
# 18-month IS legs do not fit the old 1800 s worker ceiling (T-135 saw a
# QUARTER miss it twice under k13_cm2); the exact figure is re-judged by
# the mini-run, this is the deliberate ceiling, not a forecast
JOB_TIMEOUT = 10800

CAMPAIGNS = [
    ("T58_EURGBP", "EURGBP"),
    ("T58_EURCHF", "EURCHF"),
    ("T58_GBPCAD", "GBPCAD"),
    ("T58_NZDCAD", "NZDCAD"),
    ("T40A_EURCAD", "EURCAD"),
    ("T40A_GBPJPY", "GBPJPY"),
    ("T40B_EURCAD", "EURCAD"),
    ("T40B_GBPJPY", "GBPJPY"),
]

CM2 = {"take_proffit_level1_corr_base_buy": -2,
       "take_proffit_level1_corr_base_sell": -2}
K13 = {"close_basket_at_level_base_buy": 13,
       "close_basket_at_level_base_sell": 13}
# T-160 stage B (26.08): the money-denominated basket take (core lever
# T-151) - close a basket once its floating profit NET of full round-trip
# costs reaches 2 account-currency units. Stage A made it the best single
# lever of the family in-sample (income/floor 0.0664 vs 0.0317 base, hangs
# better on 10 of 10 configs) at turnover x2.7, and T-162 measured its
# opposite border on gold. This arm asks the only question left: does it
# survive the walk-forward, on crosses, out of sample. No vol_candle
# override rides it - unlike t150's sweep arms, here the fold champion
# carries its own filter and must not be silently re-tuned.
CBM2 = {"close_basket_at_floating_money_base_buy": 2.0,
        "close_basket_at_floating_money_base_sell": 2.0}
ARMS = {
    "base_il": {},
    "cm2": dict(CM2),
    "k13_cm2": {**CM2, **K13},
    "cbm2": dict(CBM2),
}

MINI_CAMPAIGN, MINI_FOLD = "T40B_GBPJPY", "fold7"   # OOS hang -5782: loaded

OUT_ROOT = os.path.join("run_catalog", "T136_WF_EXIT")


def wf_folds(campaign: str) -> list:
    """[(fold, champ_run_id, catalog_dir, is_win, oos_win)] for done folds."""
    p = os.path.join(ROOT, "run_catalog", campaign, "wf_state.json")
    st = json.load(open(p, encoding="utf-8"))
    out = []
    for fk in sorted(st["folds"], key=lambda x: int(x[4:])):
        f = st["folds"][fk]
        if f.get("phase") != "done" or not f.get("oos_rows"):
            continue
        champ = (f.get("is_top") or [{}])[0].get("run_id")
        if not champ:
            continue
        cat = (f.get("catalog") or "").replace("\\", os.sep).replace("/", os.sep)
        if not os.path.isabs(cat):
            cat = os.path.join(ROOT, cat)
        out.append((fk, champ, cat, tuple(f["is"]), tuple(f["oos"])))
    return out


def check_schema(overrides: dict, cfg: dict) -> None:
    """config_ab's refusal, verbatim in spirit: a lever that cannot bite
    must not run (T-022 - twelve runs returned the base to the cent)."""
    from python_bridge.config import SupervisorConfig
    known = set(getattr(SupervisorConfig, "__dataclass_fields__", {}) or {})
    known |= set(cfg)
    if not known:
        raise SystemExit("схема SupervisorConfig пуста - проверка плеч "
                         "невозможна, молча пропускать её нельзя")
    bad = [k for k in overrides if k not in known]
    if bad:
        raise SystemExit(f"ОТКАЗ: у схемы нет полей {bad} - прогон вернул бы "
                         "базу и выглядел бы как «эффекта нет»")


def make_row(meta: dict, payload: dict, unknown: list, t0: float) -> dict:
    """config_ab.payload_row + recf + fold/leg identity."""
    row = cab.payload_row(meta["arm"], meta["win"][0], meta["win"][1],
                          payload, unknown, t0)
    m = (payload.get("metrics", payload)
         if isinstance(payload, dict) else {})
    recf = m.get("equity_recovery_factor")
    row.update({"fold": meta["fold"], "leg": meta["leg"],
                "recf": None if recf is None else round(float(recf), 4)})
    return row


def _one(job):
    """One (fold, arm, leg) on the interleaved path, local pool."""
    cfg_dict, symbol, meta, overrides = job
    t0 = time.time()
    from datetime import datetime
    try:
        from python_bridge.loadtest.supervisor_worker import run_one_trial
        cfg = dict(cfg_dict)
        unknown = [k for k in overrides if k not in cfg]
        cfg.update(overrides)
        res = run_one_trial(cfg, symbol,
                            datetime.fromisoformat(meta["win"][0]),
                            datetime.fromisoformat(meta["win"][1]),
                            check_stop_out=True, truncate_at_stop_out=True,
                            use_ledger_sweep=True, enable_swap=True,
                            enable_commission=True, delay_min_ms=0,
                            delay_max_ms=0, account_leverage=500,
                            use_interleaved=True,
                            reference_deposit=DEPOSIT)
        return make_row(meta, res, unknown, t0)
    except Exception as e:                                  # noqa: BLE001
        return {"arm": meta["arm"], "fold": meta["fold"], "leg": meta["leg"],
                "window": list(meta["win"]), "recf": None,
                "error": f"{type(e).__name__}: {str(e)[:200]}",
                "seconds": round(time.time() - t0, 1)}


def out_paths(campaign: str) -> tuple[str, str]:
    d = os.path.join(ROOT, OUT_ROOT, campaign)
    os.makedirs(d, exist_ok=True)
    return d, os.path.join(d, "runs.json")


def load_done(state_path: str) -> dict:
    done = {}
    for r in read_rows(state_path):
        if r.get("error") is None:
            done[(r["fold"], r["arm"], r["leg"])] = r
    return done


def base_folds(campaign: str) -> set:
    """Folds where base_il already has BOTH legs on disk.

    T-160: two EURCAD campaigns finished four more folds since T-136 ran,
    so a new arm counted over "all done folds" would be judged on 13 folds
    against a base of 9 - a wider, different sample posing as the same one.
    The comparison is pinned to the base's folds on both sides: here (what
    gets paid for) and in judge_campaign (what gets counted)."""
    _d, state_path = out_paths(campaign)
    done = load_done(state_path)
    legs: dict = {}
    for (fk, arm, leg) in done:
        if arm == "base_il":
            legs.setdefault(fk, set()).add(leg)
    return {fk for fk, lg in legs.items() if {"is", "oos"} <= lg}


def campaign_jobs(campaign: str, arm_names: list,
                  folds_filter: set | None = None) -> list:
    """[(key, cfg, meta, overrides)] for every missing (fold, arm, leg)."""
    _d, state_path = out_paths(campaign)
    done = load_done(state_path)
    jobs = []
    for fk, champ, cat, is_win, oos_win in wf_folds(campaign):
        if folds_filter and fk not in folds_filter:
            continue
        cfg = None
        for arm in arm_names:
            for leg, win in (("is", is_win), ("oos", oos_win)):
                if (fk, arm, leg) in done:
                    continue
                if cfg is None:
                    from hang_side import load_config
                    cfg = load_config(cat, champ)
                    check_schema(ARMS[arm], cfg)
                meta = {"fold": fk, "arm": arm, "leg": leg,
                        "win": (win[0], win[1]), "champ": champ}
                # the key becomes a FILENAME in dispatch's scratch dir -
                # "|" killed both local slots in 2 s on the first launch
                jobs.append((f"{fk}__{arm}__{leg}", cfg, meta, ARMS[arm]))
    return jobs


#: ЗАМОК ПЛЕЧА (T-226, 05.09.2026). Кампания пишет ОДИН runs.json, а плечи
#: (base_il, cm2, k13_cm2, cbm2, впрыснутые mtsNNNNN из t169) - разные
#: процессы. До сих пор каждый держал свой снимок списка и писал его целиком,
#: поэтому второе плечо нельзя было запустить поверх дожигания первого: чей
#: json.dump лёг последним, того и файл. Из-за этого следующее плечо ждало
#: конца хвоста - ровно та половина T-226, которая не про порядок подачи.
#:
#: mkdir атомарен и на Windows, и на Linux (тот же приём, что в
#: scripts/side_lot_sweep.py), поэтому замок - КАТАЛОГ, а не msvcrt/fcntl:
#: один код на обе машины, и висящий замок видно глазом в каталоге кампании.
#: Порог протухания - 300 с при том, что слияние с записью занимает
#: миллисекунды: столько замок может держать только труп.
LOCK_STALE_SEC = 300.0
#: ждём дольше порога протухания НАРОЧНО: пока замок не протух, его держит
#: живой писатель и ждать правильно; после порога он снимается сам, поэтому
#: досюда очередь дойти не может - и если дошла, это не тайм-аут, а поломка
LOCK_WAIT_SEC = 600.0


def lock_path(state_path: str) -> str:
    return state_path + ".lock"


@contextlib.contextmanager
def arm_lock(state_path: str, stale_sec: float = LOCK_STALE_SEC,
             wait_sec: float = LOCK_WAIT_SEC):
    """Замок кампании на время «прочитать - слить - записать»."""
    lock = lock_path(state_path)
    t0 = time.time()
    busy_denied = 0
    while True:
        try:
            os.mkdir(lock)
            break
        except FileExistsError:
            pass
        except PermissionError:
            # WINDOWS-ГОНКА, НАЙДЕНА 11.09 ПО T-267. Если mkdir попадает ровно в тот
            # миг, когда другой писатель делает rmdir, Windows отвечает не «уже есть»,
            # а «отказано в доступе» (WinError 5): каталог существует, но помечен на
            # удаление. Раньше это исключение улетало наружу и УБИВАЛО плечо кампании
            # вместо того, чтобы подождать. Напор 6 потоков x 400 захватов даёт 8 таких
            # отказов - примерно один на триста, что ровно и объясняет «второй шанс
            # три раза за неделю»: тест-страж краснел на НАСТОЯЩЕМ дефекте, а повтор
            # его маскировал. Лечение - считать этот отказ занятостью и ждать дальше;
            # если он не транзиторный, очередь упрётся в тайм-аут и скажет число.
            busy_denied += 1
            time.sleep(0.01)
            continue
        try:
            age = time.time() - os.path.getmtime(lock)
        except OSError:
            continue                     # замок исчез между двумя строками
        if age > stale_sec:
            print(f"  [t136] замок {lock} старше {stale_sec:.0f} с "
                  f"(возраст {age:.0f}) - снимаю: писатель умер", flush=True)
            try:
                os.rmdir(lock)
            except OSError:
                pass
            continue
        if time.time() - t0 > wait_sec:
            raise TimeoutError(f"замок {lock} занят дольше {wait_sec:.0f} с "
                               f"и при этом не протух - это поломка, а не "
                               f"очередь (отказов в доступе за ожидание: "
                               f"{busy_denied})")
        time.sleep(0.05)
    try:
        yield
    finally:
        try:
            os.rmdir(lock)
        except OSError:
            pass


def row_key(r: dict) -> tuple:
    """Идентичность строки: (фолд, плечо, нога) - по ней и сливаем."""
    return (r.get("fold"), r.get("arm"), r.get("leg"))


def read_rows(state_path: str) -> list:
    if not os.path.exists(state_path):
        return []
    try:
        return json.load(open(state_path, encoding="utf-8"))
    except (ValueError, OSError):
        return []


def merge_rows(base: list, incoming: list) -> list:
    """Строки `incoming` поверх `base` ПО КЛЮЧУ строки.

    Чужие ключи не трогаются вовсе - в этом весь смысл: плечо A перезаписывает
    только свои строки, строки плеча B остаются такими, какими их написал B.

    Одно исключение, и оно в пользу уже оплаченной машинной работы: строка с
    ошибкой НЕ вытесняет строку без ошибки. Иначе сорванный канал на повторном
    заходе стирал бы досчитанную ногу, и кампания теряла бы фолд целиком.
    """
    out = list(base)
    idx = {}
    for i, r in enumerate(out):
        idx[row_key(r)] = i              # дубликаты: побеждает последняя
    for r in incoming:
        k = row_key(r)
        i = idx.get(k)
        if i is None:
            idx[k] = len(out)
            out.append(r)
        elif r.get("error") is not None and out[i].get("error") is None:
            continue
        else:
            out[i] = r
    return out


def persist(state_path: str, rows: list) -> list:
    """Слить `rows` в файл кампании ПОД ЗАМКОМ и вернуть слитый список.

    Принимает ДОБАВКУ (обычно одну строку), а не весь снимок: снимок,
    сделанный в начале прогона, к моменту записи уже устарел на всё, что
    успело написать соседнее плечо. Возвращённый список - то, что реально
    лежит на диске, поэтому вызывающий обновляет свой `rows` из него.
    """
    with arm_lock(state_path):
        merged = merge_rows(read_rows(state_path), rows)
        tmp = f"{state_path}.{os.getpid()}.tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(merged, f, ensure_ascii=False, indent=1)
        os.replace(tmp, state_path)      # читатель никогда не видит полфайла
    return merged


def run_local(campaign: str, symbol: str, jobs: list, workers: int) -> list:
    import concurrent.futures as cf
    _d, state_path = out_paths(campaign)
    rows = read_rows(state_path)
    pool_jobs = [(cfg, symbol, meta, over) for _k, cfg, meta, over in jobs]
    with cf.ProcessPoolExecutor(max_workers=workers) as ex:
        for i, row in enumerate(ex.map(_one, pool_jobs), 1):
            # T-226: пишем ДОБАВКУ под замком и берём назад то, что легло на
            # диск - иначе соседнее плечо теряет свои строки
            rows = persist(state_path, [row])
            if row.get("error"):
                print(f"  {row['fold']} {row['arm']:8s} {row['leg']:3s}: "
                      f"ОШИБКА {row['error']} [{i}/{len(jobs)}]", flush=True)
            else:
                print(f"  {row['fold']} {row['arm']:8s} {row['leg']:3s}: "
                      f"recf {row['recf']} | net_liq "
                      f"{row['net_profit_liquidation']:>9,.0f} | висяк "
                      f"{(row['hang'] or 0):>8,.0f} | {row['seconds']:.0f} с "
                      f"[{i}/{len(jobs)}]", flush=True)
    return rows


#: Насколько IS-нога дороже ЛЮБОЙ OOS-ноги в оценке подачи. Число нарочно
#: больше любого мыслимого окна в сутках: порядок «сначала IS» задан ЯВНО, а
#: не выведен из того, что 18 месяцев случайно длиннее 6 - иначе плечо с
#: другой нарезкой фолдов тихо поменяло бы приоритет.
IS_FIRST = 1e6


def job_cost(key: str, job: dict) -> float:
    """Цена задания для LPT-подачи диспетчера (T-226): IS вперёд, длинные вперёд.

    Ключ - `<фолд>__<плечо>__<нога>`, окно едет в самом задании
    (__date_from__/__date_to__). Диспетчер кормит ферму по убыванию этой
    величины, поэтому 18-месячная IS-нога стартует, пока ферма пуста, а не
    последней: замер 05.09 - три такие ноги по 60+ минут на трёх ядрах при
    120 свободных, хвост около 40 минут.
    """
    from datetime import date
    d0, d1 = job.get("__date_from__"), job.get("__date_to__")
    days = 0
    if d0 and d1:
        try:
            days = (date.fromisoformat(str(d1)[:10])
                    - date.fromisoformat(str(d0)[:10])).days
        except ValueError:
            days = 0
    leg = key.rsplit("__", 1)[-1]
    return (IS_FIRST if leg == "is" else 0.0) + max(0, days)


def run_remote(campaign: str, symbol: str, jobs: list,
               local_workers: int) -> None:
    from python_bridge.dispatch import RemoteSpec, run_jobs, LostJobsError
    import threading
    _d, state_path = out_paths(campaign)
    rows = read_rows(state_path)
    dispatch_jobs, meta_by_key = {}, {}
    for key, cfg, meta, over in jobs:
        job = dict(cfg)
        job.update(over)
        job["__date_from__"], job["__date_to__"] = meta["win"]
        dispatch_jobs[key] = job
        meta_by_key[key] = (meta, [k for k in over if k not in cfg])
    w_from = min(m["win"][0] for m, _u in meta_by_key.values())
    w_to = max(m["win"][1] for m, _u in meta_by_key.values())
    lock = threading.Lock()
    t0 = time.time()

    def on_result(key: str, payload: dict) -> None:
        meta, unknown = meta_by_key[key]
        row = make_row(meta, payload, unknown, t0)
        with lock:
            rows[:] = persist(state_path, [row])

    scratch = os.path.join(ROOT, "scratch", f"t136_{campaign}")
    try:
        _res, failures = run_jobs(
            dispatch_jobs, symbol, w_from, w_to,
            worker_flags=cab._worker_flags(DEPOSIT, True),
            scratch=scratch, local_workers=local_workers,
            remote=RemoteSpec(job_timeout_sec=JOB_TIMEOUT),
            job_timeout=JOB_TIMEOUT, on_result=on_result,
            job_cost=job_cost)          # T-226: длинные ноги первыми
    except LostJobsError as e:
        print(f"  [remote] КАНАЛ УМЕР: {e} - готовое сохранено, потерянное "
              f"досчитает повторный запуск", flush=True)
        failures = e.failures
    for key, err in failures.items():
        meta, _u = meta_by_key[key]
        with lock:
            rows[:] = persist(state_path, [
                {"arm": meta["arm"], "fold": meta["fold"],
                 "leg": meta["leg"], "window": list(meta["win"]),
                 "recf": None, "error": str(err)[:200],
                 "seconds": None}])


#: РАЗДЕЛИТЕЛЬ КАМПАНИИ В КЛЮЧЕ ПАЧКИ (T-226 п.4, 06.09.2026).
#:
#: Ключ задания становится ИМЕНЕМ ФАЙЛА трижды: в scratch местного слота, в
#: каталоге подачи фермы и внутри удалённого пути scp - поэтому "::", как оно
#: писалось в постановке, сюда нельзя: двоеточие в имени файла на Windows
#: открывает АЛЬТЕРНАТИВНЫЙ ПОТОК NTFS, то есть конфиг уехал бы в поток
#: несуществующего файла молча, а не с ошибкой. Тот же класс уже стоил обоих
#: местных слотов на первом запуске ("|" в ключе, комментарий в campaign_jobs).
#:
#: "--" безопасно на обеих машинах и однозначно: имена кампаний
#: (T58_EURGBP, T40A_GBPJPY) и ключи ног (fold3__mts43200@cap0__is) состоят
#: из букв, цифр, "_", "@" и точки. Разбор всё равно НЕ делается по ключу:
#: маршрут строки - в таблице `route`, а не в её имени (см. run_remote_multi).
MULTI_SEP = "--"


def multi_key(campaign: str, key: str) -> str:
    return f"{campaign}{MULTI_SEP}{key}"


def split_multi_key(key: str) -> tuple[str, str]:
    """('T58_EURGBP', 'fold3__mts43200__is') из ключа пачки."""
    camp, _sep, rest = key.partition(MULTI_SEP)
    return camp, rest


def job_cost_multi(key: str, job: dict) -> float:
    """Цена задания в пачке НЕСКОЛЬКИХ кампаний - та же, что и в одной.

    Префикс кампании снимается, потому что job_cost читает НОГУ из хвоста
    ключа; окно едет в самом задании, поэтому 18-месячная IS-нога GBPJPY и
    18-месячная IS-нога EURGBP стоят поровну и порядок между ними решает
    порядок словаря - ровно как внутри одной кампании.

    Цена НЕ учитывает символ (тик у GBPJPY дороже, чем у EURGBP): местного
    паркета под фермерские окна тут нет, а study.tick_cost без него всё равно
    сваливается на «дни x цена дня». Монотонность по длине окна - то, ради
    чего LPT и заведён; уточнение цены символом стоит замера, которого нет.
    """
    return job_cost(split_multi_key(key)[1], job)


def run_remote_multi(by_campaign: dict, local_workers: int,
                     farm_workers: int | None = None,
                     scratch_tag: str = "multi") -> None:
    """Ноги ВСЕХ кампаний - ОДНОЙ пачкой на ферму (T-226 п.4, 06.09.2026).

    ЗАЧЕМ. run_remote подаёт ОДНУ кампанию, и WF-драйверы зовут её в цикле,
    поэтому хвост каждой кампании (её последняя длинная нога) оплачивается
    целиком. Замер 06.09 по progress.log фермы, пересчёт 104 ног: всего 6.0 ч,
    хвосты кампаний 5-100 мин (T40B_GBPJPY 108 мин всего при хвосте 100 - одна
    18-месячная IS-нога под дросселем), сумма хвостов ~230 мин = 64% прогона,
    ферма при этом сидела на 3-8 воркерах при потолке 8. Порядок тут уже не
    лечит (T-226 п.1 стоит и работает): при 8 ногах на 8 слотов очередь не
    образуется вовсе, и хвост - это длина ОДНОЙ ноги. Лечит НАЛОЖЕНИЕ
    КАМПАНИЙ: у них РАЗНЫЕ runs.json, поэтому общий писатель им не нужен, и
    единственное, что их разделяло, - цикл в драйвере.

    by_campaign: {кампания: (символ, [(ключ, cfg, meta, накладки)])} - те же
    кортежи, что строит campaign_jobs/rebase_jobs. Имя параметра НЕ
    `campaign_jobs`: так зовётся функция этого же модуля, и затенение её
    внутри тела было бы миной.

    КАК ОДНА ПАЧКА НЕСЁТ НЕСКОЛЬКО СИМВОЛОВ. run_jobs это уже умеет: задание
    может нести своё `__symbol__`/`__date_from__`/`__date_to__`, местный слот
    читает их на dispatch.py:562-564, а batch_runner - на
    remote/batch_runner.py:220-226; сессионные аргументы остаются лишь
    ФОЛБЭКОМ для заданий без них, а здесь их несёт каждое. Тот же механизм
    держит study.dispatch_multi_symbol, так что путь не новый, а переиспользован.

    КАК СТРОКА НАХОДИТ СВОЮ КАМПАНИЮ. Не разбором ключа, а таблицей `route`:
    ключ пачки -> (файл кампании, meta, неизвестные поля). Префикс нужен ТОЛЬКО
    для уникальности имени файла подачи (у двух кампаний есть fold0__base_il__is),
    а в runs.json не попадает вовсе: идентичность строки - (fold, arm, leg) из
    meta, и persist сливает её под замком СВОЕЙ кампании.
    """
    from python_bridge.dispatch import RemoteSpec, run_jobs, LostJobsError
    import threading
    dispatch_jobs: dict = {}
    route: dict = {}
    for campaign in by_campaign:
        symbol, jobs = by_campaign[campaign]
        _d, state_path = out_paths(campaign)
        for key, cfg, meta, over in jobs:
            job = dict(cfg)
            job.update(over)
            job["__symbol__"] = symbol
            job["__date_from__"], job["__date_to__"] = meta["win"]
            dkey = multi_key(campaign, key)
            dispatch_jobs[dkey] = job
            route[dkey] = (state_path, meta, [k for k in over if k not in cfg])
    if not dispatch_jobs:
        return
    w_from = min(m["win"][0] for _s, m, _u in route.values())
    w_to = max(m["win"][1] for _s, m, _u in route.values())
    # СЕССИОННЫЙ СИМВОЛ - фолбэк для заданий без __symbol__, а таких здесь нет.
    # Берётся символ САМОГО ДОРОГОГО задания, а не первый попавшийся: этим
    # именем batch_runner засевает оценку общего tick-mmap блока по своему
    # кэшу (remote/batch_runner.py:340), и заведомо чужое имя дало бы засев 0.
    dearest = max(dispatch_jobs, key=lambda k: job_cost_multi(k, dispatch_jobs[k]))
    session_symbol = dispatch_jobs[dearest]["__symbol__"]
    ordered = sorted(dispatch_jobs,
                     key=lambda k: -job_cost_multi(k, dispatch_jobs[k]))
    print(f"подача одной пачкой: кампаний {len(by_campaign)}, ног "
          f"{len(dispatch_jobs)}, первые 3 по цене " + ", ".join(ordered[:3])
          + f", последняя {ordered[-1]}", flush=True)
    lock = threading.Lock()
    t0 = time.time()

    def on_result(key: str, payload: dict) -> None:
        state_path, meta, unknown = route[key]
        row = make_row(meta, payload, unknown, t0)
        with lock:
            persist(state_path, [row])

    scratch = os.path.join(ROOT, "scratch", f"t136_{scratch_tag}")
    spec_kw = {"job_timeout_sec": JOB_TIMEOUT}
    if farm_workers:
        spec_kw["max_workers"] = int(farm_workers)
    try:
        _res, failures = run_jobs(
            dispatch_jobs, session_symbol, w_from, w_to,
            worker_flags=cab._worker_flags(DEPOSIT, True),
            scratch=scratch, local_workers=local_workers,
            remote=RemoteSpec(**spec_kw),
            job_timeout=JOB_TIMEOUT, on_result=on_result,
            job_cost=job_cost_multi)    # T-226: длинные ноги первыми, поперёк
    except LostJobsError as e:          #        кампаний, а не внутри одной
        print(f"  [remote] КАНАЛ УМЕР: {e} - готовое сохранено, потерянное "
              f"досчитает повторный запуск", flush=True)
        failures = e.failures
    for key, err in failures.items():
        state_path, meta, _u = route[key]
        with lock:
            persist(state_path, [
                {"arm": meta["arm"], "fold": meta["fold"],
                 "leg": meta["leg"], "window": list(meta["win"]),
                 "recf": None, "error": str(err)[:200],
                 "seconds": None}])


# ---------------------------------------------------------------- judge ----

def arm_fold_table(rows: list) -> dict:
    """{arm: {fold: {leg: row}}} - only error-free rows."""
    t: dict = {}
    for r in rows:
        if r.get("error") is not None:
            continue
        t.setdefault(r["arm"], {}).setdefault(r["fold"], {})[r["leg"]] = r
    return t


def judge_campaign(rows: list, arms: list) -> dict:
    """Per arm: folds_done, wf_eff, hang folds, med net_liq, income/floor,
    paired median vs base_il (OOS legs)."""
    t = arm_fold_table(rows)
    out = {}
    base = t.get("base_il", {})
    # pin every arm to the base's fold set - see base_folds()
    keep = {fk for fk, legs in base.items() if "oos" in legs} or None
    for arm in arms:
        all_folds = t.get(arm, {})
        folds = {fk: legs for fk, legs in all_folds.items()
                 if keep is None or fk in keep}
        # dropped, but never silently: a fold the arm has and the base does
        # not is unjudgeable, not free evidence
        off_base = len(all_folds) - len(folds)
        ratios, oos_rows = [], []
        neg_is = 0     # is_recf <= 0: the ratio is meaningless (minus over
        for fk, legs in sorted(folds.items()):    # minus poses as a plus -
            o, i = legs.get("oos"), legs.get("is")    # the mini caught it)
            if o is not None:
                oos_rows.append(o)
            if (o is None or i is None or o.get("recf") is None
                    or i.get("recf") is None):
                continue
            if i["recf"] <= 0:
                neg_is += 1
                continue
            ratios.append(o["recf"] / i["recf"])
        paired = [legs["oos"]["net_profit_liquidation"]
                  - base[fk]["oos"]["net_profit_liquidation"]
                  for fk, legs in sorted(folds.items())
                  if "oos" in legs and fk in base and "oos" in base[fk]]
        nl = [r["net_profit_liquidation"] for r in oos_rows]
        wf = [r["worst_floating"] for r in oos_rows
              if r.get("worst_floating") is not None]
        floor = abs(min(wf)) if wf else None
        med = stats.median(nl) if nl else None
        # TRADES belong in every результатная table (rule 25.08): a lever
        # that changes money without changing turnover, or the reverse, is
        # a different animal - cbm2's whole mechanism IS the turnover
        tr = [r["trades"] for r in oos_rows if r.get("trades") is not None]
        out[arm] = {
            "folds_done": len(ratios),
            "neg_is": neg_is,
            "off_base": off_base,
            "med_trades": (int(stats.median(tr)) if tr else None),
            "wf_eff": (round(stats.median(ratios), 4) if ratios else None),
            "oos_n": len(oos_rows),
            # None, never 0, when the arm has no OOS legs at all: an arm
            # that has not run yet scored "hangs 0" and beat the base 8/8
            # in the sign counts on the very first --judge of T-160's cbm2
            "hangs": (sum(1 for r in oos_rows if (r.get("hang") or 0) < -1)
                      if oos_rows else None),
            "med_liq": (round(med, 1) if med is not None else None),
            "ipf": (round(med / floor, 4) if med is not None and floor
                    else None),
            "paired_med": (round(stats.median(paired), 1) if paired else None),
        }
    return out


def judge(arms: list) -> int:
    per_camp = {}
    for campaign, _sym in CAMPAIGNS:
        _d, state_path = out_paths(campaign)
        if not os.path.exists(state_path):
            print(f"{campaign}: нет runs.json - пропущена")
            continue
        rows = read_rows(state_path)
        per_camp[campaign] = judge_campaign(rows, arms)

    print("кампания      плечо     folds_done(is<=0)  wf_eff   висяк/OOS  мед.нетликв  доход/пол  парная-мед  мед.сделок")
    for camp, res in per_camp.items():
        for arm in arms:
            s = res.get(arm) or {}
            if not s.get("oos_n"):
                continue
            print(f"{camp:<13} {arm:<9} {s['folds_done']:>6}/9 (-{s['neg_is']})  "
                  f"{(s['wf_eff'] if s['wf_eff'] is not None else float('nan')):>7} "
                  f"{s['hangs']:>5}/{s['oos_n']:<3} "
                  f"{(s['med_liq'] if s['med_liq'] is not None else float('nan')):>11} "
                  f"{(s['ipf'] if s['ipf'] is not None else float('nan')):>9} "
                  f"{(s['paired_med'] if s['paired_med'] is not None else float('nan')):>10} "
                  f"{(s['med_trades'] if s['med_trades'] is not None else float('nan')):>10}")
        print()
    # sign counts by campaign against base_il
    for coord, key, better in (("висяков меньше", "hangs", lambda a, b: a < b),
                               ("медиана лучше", "med_liq", lambda a, b: a > b),
                               ("доход/пол лучше", "ipf", lambda a, b: a > b),
                               ("wf_eff в пределах 0.1", "wf_eff",
                                lambda a, b: abs(a - b) < 0.1),
                               # not a merit, a FIRING check: the arm that
                               # matches the base turnover did not act
                               ("оборот выше базы", "med_trades",
                                lambda a, b: a > b)):
        line = []
        for arm in arms:
            if arm == "base_il":
                continue
            n = w = 0
            for res in per_camp.values():
                a, b = (res.get(arm) or {}).get(key), (res.get("base_il") or {}).get(key)
                if a is None or b is None:
                    continue
                n += 1
                if better(a, b):
                    w += 1
            line.append(f"{arm} {w}/{n}")
        print(f"ЗНАК ПО КАМПАНИЯМ, {coord}: " + ", ".join(line))
    print("\nШумовой пол переноса 0.21-0.34 (T-072). Агрегат без folds_done - "
          "не результат (T-128). Пол у каждой пары кампания-плечо СВОЙ.")
    return 0


def self_test() -> int:
    rows = [
        {"arm": "base_il", "fold": "fold0", "leg": "is", "error": None,
         "recf": 2.0, "net_profit_liquidation": 100.0, "hang": 0.0,
         "worst_floating": -400.0, "trades": 100},
        {"arm": "base_il", "fold": "fold0", "leg": "oos", "error": None,
         "recf": 1.0, "net_profit_liquidation": 50.0, "hang": -5.0,
         "worst_floating": -500.0, "trades": 60},
        {"arm": "cm2", "fold": "fold0", "leg": "is", "error": None,
         "recf": 2.0, "net_profit_liquidation": 90.0, "hang": 0.0,
         "worst_floating": -350.0, "trades": 110},
        {"arm": "cm2", "fold": "fold0", "leg": "oos", "error": None,
         "recf": 1.5, "net_profit_liquidation": 40.0, "hang": 0.0,
         "worst_floating": -250.0, "trades": 70},
        {"arm": "cm2", "fold": "fold1", "leg": "oos", "error": "boom",
         "recf": None},
        # negative-IS fold: ratio must be EXCLUDED and counted, not judged
        {"arm": "base_il", "fold": "fold2", "leg": "is", "error": None,
         "recf": 1.0, "net_profit_liquidation": 10.0, "hang": 0.0,
         "worst_floating": -50.0, "trades": 20},
        {"arm": "base_il", "fold": "fold2", "leg": "oos", "error": None,
         "recf": 0.5, "net_profit_liquidation": 5.0, "hang": 0.0,
         "worst_floating": -60.0, "trades": 30},
        {"arm": "cm2", "fold": "fold2", "leg": "is", "error": None,
         "recf": -0.5, "net_profit_liquidation": -10.0, "hang": 0.0,
         "worst_floating": -50.0, "trades": 20},
        {"arm": "cm2", "fold": "fold2", "leg": "oos", "error": None,
         "recf": -0.1, "net_profit_liquidation": -5.0, "hang": 0.0,
         "worst_floating": -60.0, "trades": 90},
        # T-160: a fold the ARM has and the base does not (the two EURCAD
        # campaigns grew four folds after T-136 ran). It must be dropped
        # from every coordinate and counted in off_base, never averaged in
        {"arm": "cm2", "fold": "fold3", "leg": "is", "error": None,
         "recf": 9.0, "net_profit_liquidation": 9999.0, "hang": 0.0,
         "worst_floating": -1.0, "trades": 9999},
        {"arm": "cm2", "fold": "fold3", "leg": "oos", "error": None,
         "recf": 9.0, "net_profit_liquidation": 9999.0, "hang": 0.0,
         "worst_floating": -1.0, "trades": 9999},
    ]
    res = judge_campaign(rows, ["base_il", "cm2"])
    b, c = res["base_il"], res["cm2"]
    assert b["folds_done"] == 2 and b["wf_eff"] == 0.5, b
    assert c["folds_done"] == 1 and c["neg_is"] == 1, c
    assert c["off_base"] == 1 and b["off_base"] == 0, (b, c)
    assert c["wf_eff"] == 0.75 and c["hangs"] == 0 and b["hangs"] == 1, (b, c)
    assert c["paired_med"] == -10.0, c            # med(40-50, -5-5)
    assert c["ipf"] == round(17.5 / 250.0, 4), c  # med(40, -5) / |min floats|
    assert b["oos_n"] == 2 and c["oos_n"] == 2, (b, c)  # error row excluded
    assert c["med_liq"] == 17.5, c                # fold3's 9999 must be gone
    # an arm that has NOT run scores nothing - it does not score zero
    empty = judge_campaign(rows, ["base_il", "cbm2"])["cbm2"]
    assert empty["oos_n"] == 0 and empty["hangs"] is None, empty
    assert empty["med_liq"] is None and empty["med_trades"] is None, empty
    # trades column (rule 25.08): OOS legs only, median, error row excluded
    assert b["med_trades"] == 45 and c["med_trades"] == 80, (b, c)
    # a row without trades must not crash the column, and must not pose as 0
    res2 = judge_campaign([dict(r, trades=None) for r in rows],
                          ["base_il", "cm2"])
    assert res2["base_il"]["med_trades"] is None, res2
    # T-160 arm: the field must exist in the schema, or the run would return
    # the base and read as "no effect" (T-022's twelve wasted runs)
    assert set(ARMS["cbm2"]) == {"close_basket_at_floating_money_base_buy",
                                 "close_basket_at_floating_money_base_sell"}
    assert set(ARMS["cbm2"].values()) == {2.0}, ARMS["cbm2"]
    check_schema(ARMS["cbm2"], {})
    for name, over in ARMS.items():      # no arm may be a silent no-op
        if name != "base_il":
            check_schema(over, {})
            assert over, name
    # meta identity survives make_row
    payload = {"metrics": {"net_profit": 1.0, "net_profit_liquidation": 2.0,
                           "equity_recovery_factor": 3.3333333,
                           "trades": 1, "cycles": []}}
    row = make_row({"arm": "cm2", "fold": "fold9", "leg": "is",
                    "win": ("2025-01-01", "2025-04-01")}, payload, [], time.time())
    assert (row["fold"], row["leg"], row["recf"]) == ("fold9", "is", 3.3333), row
    # T-226 п.1: цена задания - IS вперёд OOS, длиннее вперёд короче
    long_is = job_cost("fold3__mts14400__is",
                       {"__date_from__": "2023-01-01", "__date_to__": "2024-07-01"})
    short_is = job_cost("fold9__cm2__is",
                        {"__date_from__": "2024-01-01", "__date_to__": "2024-04-01"})
    oos = job_cost("fold3__mts14400__oos",
                   {"__date_from__": "2024-07-01", "__date_to__": "2025-01-01"})
    assert long_is > short_is > oos, (long_is, short_is, oos)
    assert job_cost("f__a__oos", {}) == 0.0    # окна нет - цена нулевая
    # T-226 п.2: слияние по ключу строки - чужие строки не затираются, а
    # ошибка не вытесняет уже досчитанную ногу
    a = {"fold": "fold0", "arm": "base_il", "leg": "is", "error": None, "recf": 1.0}
    b = {"fold": "fold0", "arm": "mts14400", "leg": "is", "error": None, "recf": 2.0}
    m = merge_rows([a], [b])
    assert len(m) == 2 and {row_key(r) for r in m} == {row_key(a), row_key(b)}, m
    bad = dict(a, error="boom", recf=None)
    assert merge_rows([a], [bad]) == [a], merge_rows([a], [bad])
    good2 = dict(a, recf=5.0)
    assert merge_rows([bad], [good2]) == [good2], merge_rows([bad], [good2])
    # T-226 п.4: ключ пачки. Разделитель обязан быть безопасен как ИМЯ ФАЙЛА
    # (двоеточие на Windows - альтернативный поток NTFS), а разбор - обратим
    import re as _re
    mk = multi_key("T40B_GBPJPY", "fold5__mts43200@cap0__is")
    assert _re.fullmatch(r"[A-Za-z0-9_.@-]+", mk), mk
    assert split_multi_key(mk) == ("T40B_GBPJPY", "fold5__mts43200@cap0__is")
    # ...и цена в пачке равна цене той же ноги без префикса: IS вперёд OOS
    w_long = {"__date_from__": "2023-01-01", "__date_to__": "2024-07-01"}
    w_short = {"__date_from__": "2024-07-01", "__date_to__": "2025-01-01"}
    assert job_cost_multi(multi_key("T58_EURGBP", "fold0__base_il__is"),
                          w_long) == job_cost("fold0__base_il__is", w_long)
    assert job_cost_multi(multi_key("T40A_GBPJPY", "fold1__base_il__is"),
                          w_short) > job_cost_multi(
                              multi_key("T58_EURGBP", "fold0__base_il__oos"),
                              w_long)
    print("самопроверка t136_wf_exit_family: OK")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--plan", action="store_true")
    ap.add_argument("--mini", action="store_true",
                    help=f"один фолд {MINI_CAMPAIGN}/{MINI_FOLD} локально, "
                         "с судом «рычаг сработал?»")
    ap.add_argument("--remote", action="store_true")
    ap.add_argument("--judge", action="store_true")
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--workers", type=int, default=2)
    ap.add_argument("--campaigns", nargs="+", default=None)
    # the farm has its OWN copy of the code and its own cache, so the local
    # mini proves nothing about it (CLAUDE.md). This flag is what makes the
    # remote mini possible at all: one campaign, one fold, the real dispatch
    ap.add_argument("--folds", nargs="+", default=None,
                    help="считать только эти фолды (фермерский мини)")
    ap.add_argument("--all-folds", action="store_true",
                    help="считать и фолды, которых у base_il нет "
                         "(по умолчанию сравнение приколото к фолдам базы)")
    ap.add_argument("--sequential", action="store_true",
                    help="--remote: подавать кампании ПО ОДНОЙ, как до T-226 "
                         "п.4 (по умолчанию две и больше идут одной пачкой)")
    a = ap.parse_args()

    if a.self_test:
        return self_test()
    if a.judge:
        return judge(list(ARMS))

    camps = [(c, s) for c, s in CAMPAIGNS
             if not a.campaigns or c in a.campaigns]

    if a.plan:
        total = 0
        for campaign, _sym in camps:
            pin = None if a.all_folds else base_folds(campaign)
            jobs = campaign_jobs(campaign, list(ARMS), pin)
            total += len(jobs)
            n_is = sum(1 for _k, _c, m, _o in jobs if m["leg"] == "is")
            print(f"  {campaign}: к счёту {len(jobs)} "
                  f"(IS-ног {n_is}, OOS {len(jobs) - n_is}; фолдов базы "
                  f"{len(base_folds(campaign))} из "
                  f"{len(wf_folds(campaign))} готовых)")
        print(f"итого прогонов {total}; потолок задания {JOB_TIMEOUT} с")
        return 0

    if a.mini:
        # OOS legs of every arm (does each lever fire on a loaded window?)
        # + IS legs of base_il, k13_cm2 and cbm2 (ceiling sizing: cbm2 runs
        # x2.7 the turnover in-sample, and an 18-month IS leg already blew
        # the old 1800 s ceiling under k13_cm2)
        jobs = campaign_jobs(MINI_CAMPAIGN, list(ARMS), {MINI_FOLD})
        jobs = [j for j in jobs
                if j[2]["leg"] == "oos" or j[2]["arm"] in ("base_il",
                                                           "k13_cm2",
                                                           "cbm2")]
        sym = dict(CAMPAIGNS)[MINI_CAMPAIGN]
        print(f"МИНИ: {MINI_CAMPAIGN} {MINI_FOLD}, {len(jobs)} прогонов, "
              f"{a.workers} воркера", flush=True)
        rows = run_local(MINI_CAMPAIGN, sym, jobs, a.workers)
        t = arm_fold_table(rows)
        get = lambda arm, leg: t.get(arm, {}).get(MINI_FOLD, {}).get(leg)  # noqa: E731
        b, c, k = get("base_il", "oos"), get("cm2", "oos"), get("k13_cm2", "oos")
        cb = get("cbm2", "oos")
        ok = True
        for name, arm_row, ref_row, ref_name in (
                ("cm2", c, b, "base_il"), ("k13_cm2", k, c, "cm2"),
                ("cbm2", cb, b, "base_il")):
            if arm_row is None or ref_row is None:
                print(f"МИНИ-СУД: нет строки для {name} - ПРОВАЛ")
                ok = False
                continue
            same = (arm_row["net_profit_liquidation"]
                    == ref_row["net_profit_liquidation"]
                    and arm_row.get("trades") == ref_row.get("trades"))
            print(f"МИНИ-СУД: {name} против {ref_name}: "
                  f"net_liq {ref_row['net_profit_liquidation']} -> "
                  f"{arm_row['net_profit_liquidation']}, trades "
                  f"{ref_row.get('trades')} -> {arm_row.get('trades')} - "
                  f"{'ТОЖДЕСТВО, рычаг НЕ СРАБОТАЛ' if same else 'рычаг сработал'}")
            ok = ok and not same
        for arm in ("base_il", "k13_cm2", "cbm2"):
            r = get(arm, "is")
            if r is None or r.get("error"):
                print(f"МИНИ-СУД: IS-нога {arm} не досчиталась - ПРОВАЛ")
                ok = False
            else:
                print(f"МИНИ-СУД: IS-нога {arm}: {r['seconds']:.0f} с "
                      f"(потолок {JOB_TIMEOUT})")
        if b is not None:
            print(f"СПРАВКА (не суд): пер-сторонняя OOS-нога чемпиона в "
                  f"wf_state была net 1027.32 / liq -4754.75; interleaved "
                  f"base_il дала net {b['net_profit']} / "
                  f"liq {b['net_profit_liquidation']}")
        print("МИНИ:", "ПРИНЯТ" if ok else "ОТВЕРГНУТ")
        return 0 if ok else 1

    # full sweep
    t0 = time.time()
    plan_by_camp: dict = {}
    for i, (campaign, sym) in enumerate(camps, 1):
        pin = None if a.all_folds else base_folds(campaign)
        if a.folds:
            pin = set(a.folds) if pin is None else (pin & set(a.folds))
        jobs = campaign_jobs(campaign, list(ARMS), pin)
        print(f"\n[{i}/{len(camps)}] {campaign} ({sym}): к счёту {len(jobs)}, "
              f"прошло {(time.time() - t0) / 3600:.1f} ч", flush=True)
        if jobs:
            plan_by_camp[campaign] = (sym, jobs)
    # T-226 п.4: несколько кампаний на ферму идут ОДНОЙ пачкой, иначе хвост
    # каждой оплачивается отдельно. Одна кампания - это и так одна пачка,
    # поэтому старый путь остаётся ровно тем же (и остаётся доступным целиком
    # через --sequential: у него другой scratch и другое пространство имён).
    if a.remote and not a.sequential and len(plan_by_camp) >= 2:
        run_remote_multi(plan_by_camp, a.workers, scratch_tag="t136_sweep")
    else:
        for campaign, (sym, jobs) in plan_by_camp.items():
            if a.remote:
                run_remote(campaign, sym, jobs, a.workers)
            else:
                run_local(campaign, sym, jobs, a.workers)
    print(f"\nСВИП ЗАВЕРШЁН за {(time.time() - t0) / 3600:.1f} ч", flush=True)
    return judge(list(ARMS))


if __name__ == "__main__":
    sys.exit(main())
