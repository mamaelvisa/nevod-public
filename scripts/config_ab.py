# -*- coding: utf-8 -*-
"""T70: A/B of arbitrary config overrides over the census's real quarters.

Born 2026-08-12 from the depth table: 766 baskets of 720 831 (0.106%), all
of them at knees 14-15, lose 2 964 678 while the other 720 065 earn
963 938. Every hang is a CEILING event - none ever stopped shallower than
knee 14 - so the two obvious interventions both live in the config and
neither needs an engine change:

  freeze:K  max_open_orders_base_{side} = K. The ladder stops adding knees
            and the basket keeps waiting for its take-profit. Nothing is
            booked, nothing is given up - exposure simply stops growing.
            This is the reflex the excursion census recommends: the only
            kind that cannot lose twice is the kind that FORGOES rather
            than BETS.
  close:M   guard_close_all_by_drawdown_money = M. The account closes at a
            floating loss of M. Priced from T69's validated ladder: knee 13
            books -1 546, so M=1546 approximates "close instead of opening
            knee 14".

            HONEST GAP: this guard is ACCOUNT-level, not per-basket - it
            closes the profitable side too. In these runs the buy side
            exits flat anyway (measured, hang_side.py), so the
            contamination is small, but it is a real difference from the
            rule as stated and the report says so.

The base arm is FREE: the T4b census already ran this exact config over
these exact quarters, so it is read from disk rather than recomputed.

    python -X utf8 scripts/config_ab.py run_catalog/T42_XAUUSD_1M/fold7_IS \\
        73730c78 XAUUSD --deposit 1000000 --workers 2 \\
        --arms "freeze13=max_open_orders_base_buy:13,max_open_orders_base_sell:13" \\
               "close13=guard_close_all_by_drawdown_money:1546"
"""
from __future__ import annotations

import argparse
import json
import os
import statistics as st
import sys
import time
from datetime import datetime

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))


def parse_arm(spec: str) -> dict:
    """'name=field:value,field:value' -> {"name":..., "overrides": {...}}"""
    if "=" not in spec:
        raise SystemExit(f"плечо {spec!r}: ожидаю имя=поле:значение[,поле:значение]")
    name, body = spec.split("=", 1)
    over = {}
    for part in body.split(","):
        if not part.strip():
            continue
        if ":" not in part:
            raise SystemExit(f"плечо {name}: кусок {part!r} без двоеточия")
        field, value = part.split(":", 1)
        # BOOLEAN FIELDS NEED A REAL bool, NOT A TRUTHY STAND-IN (T-163,
        # 26.08). validate() type-checks them, so `use_probe:1` dies with
        # "use_probe must be true/false, got 1" - measured, one mini run
        # spent on it. Handled before int() precisely because 1/0 would
        # otherwise parse as ints and fail the same way. This also closes a
        # live trap in the string fallback below: "false" is a TRUTHY
        # string, so `use_probe:false` would have switched the probe ON
        # while reading as if it switched it off.
        if value.strip().lower() in ("true", "false"):
            over[field.strip()] = value.strip().lower() == "true"
            continue
        try:
            over[field.strip()] = int(value)
        except ValueError:
            try:
                over[field.strip()] = float(value)
            except ValueError:
                # ENUM FIELDS ARE STRINGS (T-163, 26.08). gap_control is
                # "op_stop"/"inc_lot"/"no_gap" and tp_type_base_* is
                # "tp_avg"/"tp_level_without_loss" - both are TUNABLE_FIELDS,
                # both are in every card, and neither could be A/B'd here at
                # all: float() raised an uncaught ValueError and the sweep
                # died in argument parsing. That is part of why the T-153
                # census found these axes never rotated. A typo is still
                # caught downstream - main()'s `known` check rejects an
                # unknown FIELD, and SupervisorConfig.validate() rejects a
                # VALUE outside the enum (config.py:1677/1682).
                over[field.strip()] = value.strip()
    return {"name": name.strip(), "overrides": over}


def _one(job):
    """One (arm, quarter) on the fast per-side path. Never raises into the pool."""
    cfg_dict, symbol, a, b, deposit, arm, interleaved = job
    t0 = time.time()
    try:
        from python_bridge.loadtest.supervisor_worker import run_one_trial
        cfg = dict(cfg_dict)
        unknown = [k for k in arm["overrides"] if k not in cfg]
        cfg.update(arm["overrides"])
        # ACCOUNT GUARDS ONLY EXIST IN THE INTERLEAVED DRIVER (2026-08-13).
        # run_one_trial defaults use_interleaved=False and then runs the two
        # sides independently - and supervisor_worker says so in as many
        # words: the per-side path "structurally cannot" evaluate a guard,
        # because a guard reads the COMBINED cross-side account equity that
        # only run_interleaved computes. The T76 pilot was launched without
        # it and returned the base result TO THE CENT on three hang quarters
        # in a row before the third row made the pattern undeniable. Every
        # guard arm would have come back a copy of the baseline, and the
        # experiment would have "shown" that stand-down does nothing.
        # Comes with a price that must not be hidden: this is a DIFFERENT
        # execution path, so an arm run here is not comparable to a census
        # row computed the per-side way. Any run that touches guard_* fields
        # therefore has to bring its OWN interleaved baseline - see the
        # --interleaved flag and the base arm it forces.
        res = run_one_trial(cfg, symbol, datetime.fromisoformat(a),
                            datetime.fromisoformat(b),
                            check_stop_out=True, truncate_at_stop_out=True,
                            use_ledger_sweep=True, enable_swap=True,
                            enable_commission=True, delay_min_ms=0,
                            delay_max_ms=0, account_leverage=500,
                            use_interleaved=interleaved,
                            reference_deposit=deposit)
        return payload_row(arm["name"], a, b, res, unknown, t0)
    except Exception as e:                                  # noqa: BLE001
        return {"arm": arm["name"], "window": [a, b],
                "error": f"{type(e).__name__}: {str(e)[:200]}",
                "seconds": round(time.time() - t0, 1)}


def payload_row(arm_name: str, a: str, b: str, res: dict,
                unknown: list, t0: float) -> dict:
    """One runs.json row from a run_one_trial payload.

    Extracted from _one (23.08, T-132 farm path) so the LOCAL pool and the
    REMOTE dispatcher build byte-identical rows from the same payload shape -
    remote_worker is a thin adapter over the same canonical run_one_trial."""
    try:
        m = res.get("metrics", res) if isinstance(res, dict) else {}
        net, liq = m.get("net_profit"), m.get("net_profit_liquidation")
        # beside metrics, not inside - see quarter_census.py's note; None
        # rather than 0.0 so an absent curve cannot pose as a flat one
        hc = (res.get("hourly_curves") if isinstance(res, dict) else None) or {}
        worst = None
        for key in ("long", "short"):
            fm = [x for x in ((hc.get(key) or {}).get("floating_min") or [])
                  if x is not None]
            if fm:
                worst = (worst or 0.0) + min(fm)
        # AND SO DO THE BASKETS - the line above knew it and this one did not
        # (fixed 14.08.2026). It read m["cycles"], which is always absent, so
        # open_baskets was 0 in EVERY row of every runs.json this script has
        # ever written: a column claiming no arm ever left a basket open,
        # produced without once looking at a basket. Fall back to metrics only,
        # so a future payload reshuffle cannot zero it again.
        cyc = (res.get("cycles") if isinstance(res, dict) else None) or m.get("cycles") or []
        trades = m.get("trades")
        # Traded, but no baskets = a broken instrument, not a clean arm. None,
        # never 0 - and the driver shouts about it, because this exact zero
        # passed for weeks precisely by looking like a measurement.
        silent_zero = bool(trades) and not cyc
        deep = [c for c in cyc if not c.get("closed")]
        return {"arm": arm_name, "window": [a, b],
                "net_profit": None if net is None else round(float(net), 2),
                "net_profit_liquidation": None if liq is None else round(float(liq), 2),
                "hang": None if (net is None or liq is None) else round(float(liq) - float(net), 2),
                "trades": trades,
                "open_baskets": None if silent_zero else len(deep),
                "silent_zero": silent_zero,
                "worst_floating": None if worst is None else round(worst, 2),
                # ТОЖЕ РЯДОМ С metrics, и ещё на уровень глубже - в "outcome".
                # Читалось из metrics, поэтому stopped_out был False в КАЖДОЙ
                # строке каждого runs.json: колонка утверждала, что ни одно
                # плечо ни разу не слило счёт, ни разу не посмотрев на стоп-аут.
                # Форма взята с quarter_census.py, где она уже проверена.
                "stopped_out": bool(((res.get("stop_out") or {}).get("outcome")
                                     or {}).get("stopped_out")),
                "unknown_fields": unknown,
                "seconds": round(time.time() - t0, 1), "error": None}
    except Exception as e:                                  # noqa: BLE001
        return {"arm": arm_name, "window": [a, b],
                "error": f"{type(e).__name__}: {str(e)[:200]}",
                "seconds": round(time.time() - t0, 1)}


#: flags handed to remote_worker/supervisor_worker CLI - MUST mirror the
#: kwargs _one passes to run_one_trial above, or the farm computes a
#: different experiment than the local pool. remote_worker's own defaults
#: cover grace (21) and conversion (static).
def _worker_flags(deposit: float, interleaved: bool) -> list:
    flags = ["--check-stop-out", "--truncate-at-stop-out",
             "--use-ledger-sweep", "--enable-swap", "--enable-commission",
             "--delay-min-ms", "0", "--delay-max-ms", "0",
             "--account-leverage", "500",
             "--reference-deposit", str(deposit)]
    if interleaved:
        flags.append("--interleaved")
    return flags


def row_fingerprint(cfg_dict: dict, overrides: dict, window, symbol: str,
                    deposit: float, interleaved: bool) -> str:
    """T-504 / rv-shared-1 H6: the resume key of a runs.json row is the WHOLE
    input, not (arm NAME, window). Changing `freeze13=...:13` to `:9`, or
    --deposit, or --interleaved used to reuse the old rows ("к счёту 0").
    _worker_flags carries deposit and interleaved, and mirrors the kwargs _one
    passes to run_one_trial, so both paths share one key."""
    from python_bridge.catalog.fingerprint import config_fingerprint
    return config_fingerprint({**cfg_dict, **overrides, "symbol": symbol},
                              tuple(window),
                              worker_flags=_worker_flags(deposit, interleaved),
                              deposit=deposit, ledger_sweep=True)


def split_done(rows: list, arms: list, wins: list, cfg_dict: dict, symbol: str,
               deposit: float, interleaved: bool) -> tuple:
    """(done {(arm, window): row}, superseded rows). A stored row counts as
    done only if it computed without error AND its recorded fingerprint equals
    this run's for that arm and window. Everything else - an error row (a
    transient LostJobsError must be retried, as run_remote promises), a row of
    another input, a row written before T-504 without a fingerprint - is
    handed back to be archived beside runs.json, never silently dropped."""
    from python_bridge.catalog.fingerprint import FP_KEY
    want = {(arm["name"], tuple(w)): row_fingerprint(cfg_dict, arm["overrides"], w,
                                                     symbol, deposit, interleaved)
            for arm in arms for w in wins}
    done, superseded = {}, []
    for r in rows:
        k = (r.get("arm"), tuple(r.get("window") or ()))
        if r.get("error") is None and r.get(FP_KEY) and r.get(FP_KEY) == want.get(k):
            done[k] = r
        elif k in want or r.get("error") is not None:
            superseded.append(r)
        else:
            # a row of an arm/window this run does not ask about: not ours to
            # judge, keep it where it is
            done[k] = r
    return done, superseded


def run_remote(cfg_dict: dict, symbol: str, arms: list, todo: list,
               deposit: float, interleaved: bool, local_workers: int,
               state_path: str, rows: list) -> None:
    """Dispatch the missing (arm, window) pairs through dispatch.run_jobs:
    the FARMNODE pulls from the shared queue, local slots yield to it (T-044).

    Persist-as-you-go: every finished pair lands in runs.json immediately,
    so a dead channel loses nothing already computed. On LostJobsError the
    finished part is saved first and the error re-raised - resume recomputes
    only the genuinely missing pairs."""
    from python_bridge.dispatch import RemoteSpec, run_jobs, LostJobsError
    import threading
    arm_by_name = {arm["name"]: arm for arm in arms}
    jobs = {}
    for arm_name, (w0, w1) in todo:
        arm = arm_by_name[arm_name]
        job = dict(cfg_dict)
        job.update(arm["overrides"])
        job["__date_from__"], job["__date_to__"] = w0, w1
        jobs[f"{arm_name}__{w0}"] = job
    wins_by_key = {f"{arm_name}__{w0}": (arm_name, w0, w1)
                   for arm_name, (w0, w1) in todo}
    w_from = min(w0 for _n, (w0, _w1) in todo)
    w_to = max(w1 for _n, (_w0, w1) in todo)
    # МАНИФЕСТ ОПЫТА (T-320) ЗДЕСЬ - РЕГИСТРАТОР, А НЕ СТОРОЖ, и это надо понимать.
    # Руки тут строятся правками поверх ОДНОЙ базы (job = cfg_dict + overrides), значит
    # необъявленных отличий не бывает ПО ПОСТРОЕНИЮ: объявленный рычаг и есть ключи
    # правок. Ловит манифест там, где руки приходят из РАЗНЫХ источников - две карточки,
    # чемпион против кандидата. Пользы здесь две: манифест ложится файлом рядом с
    # состоянием (студийные карточки конфиг не несут, и без него запись теряется) и
    # проверяет предсказание задачи.
    try:
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        from experiment_manifest import check_or_die
        for arm in arms:
            check_or_die(dict(cfg_dict), {**cfg_dict, **arm["overrides"]},
                         sorted(arm["overrides"]),
                         mode=os.environ.get("NEVOD_MANIFEST_MODE", "warn"),
                         task=os.environ.get("NEVOD_TASK") or None,
                         legs=[symbol], legs_measure="одна нога, позиционный аргумент",
                         out=os.path.join(os.path.dirname(state_path),
                                          "manifest_%s.json" % arm["name"]),
                         recipe={"date_from": w_from, "date_to": w_to,
                                 "deposit": deposit})
    except SystemExit:
        raise
    except Exception as exc:                                # noqa: BLE001
        print("[config_ab] манифест не построен (%s: %s) - прогон продолжается"
              % (type(exc).__name__, str(exc)[:120]))
    lock = threading.Lock()
    t0 = time.time()

    def on_result(key: str, payload: dict) -> None:
        arm_name, w0, w1 = wins_by_key[key]
        arm = arm_by_name[arm_name]
        unknown = [k for k in arm["overrides"] if k not in cfg_dict]
        row = payload_row(arm_name, w0, w1, payload, unknown, t0)
        if row.get("error") is None:
            row["input_fp"] = row_fingerprint(cfg_dict, arm["overrides"], (w0, w1),
                                              symbol, deposit, interleaved)
        with lock:
            rows.append(row)
            json.dump(rows, open(state_path, "w", encoding="utf-8"),
                      ensure_ascii=False, indent=1)

    scratch = os.path.join(ROOT, "scratch",
                           "config_ab_" + os.path.basename(
                               os.path.dirname(state_path)))
    try:
        results, failures = run_jobs(
            jobs, symbol, w_from, w_to,
            worker_flags=_worker_flags(deposit, interleaved),
            scratch=scratch, local_workers=local_workers,
            remote=RemoteSpec(), on_result=on_result)
    except LostJobsError as e:
        # finished work is already on disk via on_result; the lost pairs
        # stay absent from runs.json and a rerun recomputes exactly them
        print(f"  [remote] КАНАЛ УМЕР: {e} - готовое сохранено, "
              f"потерянное досчитает повторный запуск", flush=True)
        failures = e.failures
    for key, err in failures.items():
        arm_name, w0, w1 = wins_by_key[key]
        with lock:
            rows.append({"arm": arm_name, "window": [w0, w1],
                         "error": str(err)[:200], "seconds": None})
            json.dump(rows, open(state_path, "w", encoding="utf-8"),
                      ensure_ascii=False, indent=1)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("catalog_dir")
    ap.add_argument("run_id")
    ap.add_argument("symbol")
    ap.add_argument("--deposit", type=float, default=1000000.0)
    ap.add_argument("--workers", type=int, default=2)
    ap.add_argument("--arms", nargs="+", required=True)
    ap.add_argument("--interleaved", action="store_true",
                    help="переплетённый драйвер - ОБЯЗАТЕЛЕН для любых плеч с guard_*; "
                         "база из переписи тогда не годится и считается заново")
    ap.add_argument("--census", default=None)
    ap.add_argument("--out", default=None)
    ap.add_argument("--remote", action="store_true",
                    help="считать через dispatch.run_jobs: ферма тянет из "
                         "общей очереди, местные слоты (--workers) уступают "
                         "ей по правилу T-044; ядро фермы под нагрузкой в "
                         "1.68 раза быстрее здешнего (T-127)")
    a = ap.parse_args()

    from hang_side import load_config
    cfg_dict = load_config(a.catalog_dir, a.run_id)

    census_path = a.census or os.path.join(
        ROOT, "run_catalog", f"T4B_QUARTER_CENSUS_{a.run_id}", "quarters.json")
    if not os.path.exists(census_path):
        raise SystemExit(f"переписи нет: {census_path}")
    census = json.load(open(census_path, encoding="utf-8"))["rows"]
    wins = [tuple(r["window"]) for r in census if r.get("error") is None]
    base_rows = [{"arm": "base", "window": list(w),
                  "net_profit": r.get("net_profit"),
                  "net_profit_liquidation": r.get("net_profit_liquidation"),
                  "hang": r.get("hang"), "trades": r.get("trades"),
                  "worst_floating": r.get("worst_floating"),
                  "stopped_out": r.get("stopped_out"), "error": None}
                 for r, w in zip(census, [tuple(x["window"]) for x in census])
                 if r.get("error") is None]

    arms = [parse_arm(s) for s in a.arms]
    # ПЛЕЧО, КОТОРОЕ НЕ МОЖЕТ УКУСИТЬ, НЕ ЗАПУСКАЕТСЯ (15.08, T-022).
    # Драйвер и раньше ВЫЧИСЛЯЛ unknown_fields и клал их в строку результата -
    # то есть знал ответ и молчал. Двенадцать прогонов вернули базу до цента,
    # причину искали в срезе и в режиме фильтра, а она лежала в runs.json с
    # первого запуска: у карточки PARETO3_AUDUSD нет ключей close_basket_at_level
    # и reopen_after_depth_close_* вовсе - это более ранняя версия схемы
    # конфига, до полей Т80. Смоук t80_smoke.py работал именно потому, что брал
    # золотую карточку T42, где эти ключи ЕСТЬ.
    # Проверка стоит ДО прогонов, а не в отчёте после: сторож, поставленный
    # после точки невозврата, не сторожит.
    # СПРАШИВАЕМ У СХЕМЫ, А НЕ У КАРТОЧКИ (исправлено 16.08). Первая редакция
    # проверяла `k not in cfg_dict` и отвергала законные плечи: карточка НЕ
    # хранит поля, оставшиеся в умолчании, поэтому close_basket_at_level_base_*
    # нет ни в одной из 9983 карточек, хотя поле у SupervisorConfig есть
    # (config.py:845). Правильный вопрос - знает ли такое поле СХЕМА: тогда
    # опечатка по-прежнему отвергается, а добавление умолчательного поля
    # проходит.
    from python_bridge.config import SupervisorConfig
    known = set(getattr(SupervisorConfig, "__dataclass_fields__", {}) or {})
    known |= set(cfg_dict)
    if not known:
        raise SystemExit("не удалось получить список полей SupervisorConfig - "
                         "проверка плеч невозможна, и молча пропускать её "
                         "нельзя")
    bad = {arm["name"]: [k for k in arm["overrides"] if k not in known]
           for arm in arms}
    bad = {n: ks for n, ks in bad.items() if ks}
    if bad:
        raise SystemExit(
            "ОТКАЗ: у конфига нет полей, которые плечо собирается менять - "
            "прогон вернул бы базу и выглядел бы как «эффекта нет»:\n"
            + "\n".join(f"  {n}: {', '.join(ks)}" for n, ks in bad.items())
            + "\nВозьмите карточку, чья схема несёт эти поля, или добавьте их "
              "в конфиг явно.")
    out_dir = a.out or os.path.join(ROOT, "run_catalog", f"T70_CONFIG_AB_{a.run_id}")
    os.makedirs(out_dir, exist_ok=True)
    state_path = os.path.join(out_dir, "runs.json")
    done = {}
    if os.path.exists(state_path):
        from python_bridge.catalog.fingerprint import archive_superseded
        done, superseded = split_done(
            json.load(open(state_path, encoding="utf-8")), arms, wins, cfg_dict,
            a.symbol, a.deposit, a.interleaved)
        if superseded:
            # T-504: never deleted - moved beside runs.json with the reason
            # readable from the rows themselves (error / other input / no fp)
            archive_superseded(os.path.join(out_dir, "runs_superseded.json"),
                               superseded)
            json.dump(list(done.values()), open(state_path, "w", encoding="utf-8"),
                      ensure_ascii=False, indent=1)
            print(f"[resume] строк другого входа или с ошибкой: {len(superseded)} - "
                  f"пересчёт; старые отложены в runs_superseded.json", flush=True)
    if not a.interleaved:
        for r in base_rows:
            done.setdefault(("base", tuple(r["window"])), r)
    else:
        print("[interleaved] база переписи НЕ подставляется: другой путь "
              "движка, её надо считать своим плечом", flush=True)

    jobs = [(cfg_dict, a.symbol, w[0], w[1], a.deposit, arm, a.interleaved)
            for arm in arms for w in wins if (arm["name"], w) not in done]
    print(f"плеч {len(arms)}{'' if a.interleaved else ' + база из переписи'}, кварталов {len(wins)}, "
          f"к счёту {len(jobs)}", flush=True)
    for arm in arms:
        print(f"  {arm['name']:12s} {arm['overrides']}", flush=True)

    if a.remote:
        rows = list(done.values())
        todo = [(arm["name"], w) for arm in arms for w in wins
                if (arm["name"], w) not in done]
        if todo:
            run_remote(cfg_dict, a.symbol, arms, todo, a.deposit,
                       a.interleaved, a.workers, state_path, rows)
        report(rows, out_dir)
        return 0

    import concurrent.futures as cf
    rows = list(done.values())
    with cf.ProcessPoolExecutor(max_workers=a.workers) as ex:
        for i, res in enumerate(ex.map(_one, jobs), 1):
            if res.get("error") is None:
                _c, _s, w0, w1, _d, arm, _il = jobs[i - 1]
                res["input_fp"] = row_fingerprint(cfg_dict, arm["overrides"],
                                                  (w0, w1), a.symbol, a.deposit,
                                                  a.interleaved)
            rows.append(res)
            json.dump(rows, open(state_path, "w", encoding="utf-8"),
                      ensure_ascii=False, indent=1)
            if res.get("error"):
                print(f"  {res['arm']:12s} {res['window'][0]}: ОШИБКА "
                      f"{res['error']} [{i}/{len(jobs)}]", flush=True)
            else:
                if res.get("unknown_fields"):
                    print(f"  !! {res['arm']}: полей нет в конфиге: "
                          f"{res['unknown_fields']}", flush=True)
                if res.get("silent_zero"):
                    print(f"  !! {res['arm']} {res['window'][0]}: корзин 0 при "
                          f"trades={res['trades']} - счётчик корзин сломан, "
                          f"open_baskets записан как None (не 0)", flush=True)
                print(f"  {res['arm']:12s} {res['window'][0]}: "
                      f"net_liq {res['net_profit_liquidation']:>10,.0f} | "
                      f"висяк {res['hang']:>10,.0f} | "
                      f"{res['seconds']:.0f} с [{i}/{len(jobs)}]", flush=True)
    report(rows, out_dir)
    return 0


def report(rows: list, out_dir: str) -> None:
    by = {}
    for r in rows:
        if r.get("error") is None and r.get("net_profit_liquidation") is not None:
            by.setdefault(r["arm"], []).append(r)
    lines = ["", "ПЛЕЧО         кварталов     сумма   медиана    худший  худший/медиана  висяков"]
    for arm in sorted(by, key=lambda k: (k != "base", k)):
        rs = by[arm]
        nl = [r["net_profit_liquidation"] for r in rs]
        med, worst = st.median(nl), min(nl)
        hangs = sum(1 for r in rs if (r.get("hang") or 0) < -1)
        ratio = worst / med if med else float("nan")
        lines.append(f"{arm:12s} {len(rs):>10} {sum(nl):>9,.0f} {med:>9,.0f} "
                     f"{worst:>9,.0f} {ratio:>15.1f} {hangs:>8}")
    lines += ["",
              "Судим ОТНОШЕНИЕМ худшего квартала к медианному: сумма и средние",
              "у сеточной стратегии определяются одним хвостом, а отношение",
              "показывает, сдвинулся ли сам хвост.",
              "",
              "ОГОВОРКА по плечу close*: guard_close_all_by_drawdown_money",
              "закрывает СЧЁТ, а не одну корзину - вместе с тонущей стороной",
              "закрывается и прибыльная. У этих прогонов покупающая сторона",
              "выходит в ноль сама, поэтому загрязнение мало, но оно есть."]
    text = "\n".join(lines)
    print(text, flush=True)
    with open(os.path.join(out_dir, "report.txt"), "w", encoding="utf-8") as f:
        f.write(text + "\n")


if __name__ == "__main__":
    raise SystemExit(main())
