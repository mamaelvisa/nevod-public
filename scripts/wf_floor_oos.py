# -*- coding: utf-8 -*-
"""Пункт 1 планки ВНЕ ВЫБОРКИ: доход на доллар пола на OOS-ногах walk-forward.

ЗАЧЕМ. Планка для реальных денег требует, чтобы доход на доллар пола был
положителен И воспроизведён на втором инструменте. Сегодня это число есть
только у ЗАМОРОЖЕННЫХ ЧЕМПИОНОВ НА ИХ ЖЕ IS-ФОЛДАХ (Т71, Т72, Т73), то есть
у конфигов, отобранных на тех самых данных, на которых и меряется. Такое
число ничего не обещает: третий пункт планки прямо требует walk-forward, а
не переписи замороженного конфига.

Готовые walk-forward'ы есть (11 линий по 5 фолдов), но их OOS-ноги хранят
только net/liq/recf/trades/pit - НИ ХУДШЕЙ ПЛАВАЮЩЕЙ, НИ ПИКА МАРЖИ, а без
них пол не считается. Поэтому ноги надо прогнать заново, сохранив почасовые
кривые. Это дёшево: 5 фолдов x top-N ног по полгода FX.

ЧТО СЧИТАЕТ. Ту же величину и по той же формуле, что floor_ab (правило
резерва so50, capital_floor.floor_estimate), но на ВЫХОДНЫХ окнах:

    ПОЛ = (|худшая плавающая| + доля пика маржи) x 1.25
    доход/пол = сумма net_liq по ногам / ПОЛ

    python -X utf8 scripts/wf_floor_oos.py --wf run_catalog/WF_EURCAD_SGB \
        --symbol EURCAD --workers 8 --require-cache --set vol_candle_max_size=0

ЧЕСТНАЯ ГРАНИЦА, читать вместе с числом: пол оценивается по ОДНОМУ
реализованному пути, и оговорка Т38 в силе - худшая точка одного пути
недооценивает хвост. Это оценка снизу, не гарантия. Плюс у золота индекс
хвоста заходов около 1.35: среднее есть, дисперсии нет, и сумма по ногам
сама по себе ничего не доказывает.
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import sys
import time
from datetime import datetime

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))


def parse_set(items):
    out = {}
    for it in items or []:
        if "=" not in it:
            raise SystemExit(f"--set {it!r}: ожидаю ПОЛЕ=ЗНАЧЕНИЕ")
        k, v = it.split("=", 1)
        try:
            out[k.strip()] = int(v)
        except ValueError:
            try:
                out[k.strip()] = float(v)
            except ValueError:
                out[k.strip()] = v.strip()
    return out


def load_config(catalog_dir: str, run_id: str) -> dict | None:
    for p in glob.glob(os.path.join(catalog_dir, f"*{run_id}*.json")):
        try:
            with open(p, encoding="utf-8") as f:
                return json.load(f)["config"]
        except Exception:                                   # noqa: BLE001
            continue
    return None


def joint_curve(curves):
    """Худшая ПЛАВАЮЩАЯ и пик маржи, суммой по сторонам за час.

    Копия joint_curve из floor_ab: обе стороны складываются в один час, что
    ГЛУБЖЕ истинного минимума суммы, то есть пол оценивается в безопасную
    сторону. Кривые лежат РЯДОМ с metrics, не внутри.
    """
    fl, mg = [], []
    if not curves:
        return fl, mg
    n = max((len((s or {}).get("floating_min") or []) for s in curves.values()),
            default=0)
    for h in range(n):
        f = m = 0.0
        seen = False
        for s in curves.values():
            fmin = (s or {}).get("floating_min") or []
            mcl = (s or {}).get("margin_close") or []
            if h < len(fmin) and fmin[h] is not None:
                f += float(fmin[h])
                seen = True
            if h < len(mcl) and mcl[h] is not None:
                m += float(mcl[h])
        if seen:
            fl.append(f)
            mg.append(m)
    return fl, mg


def _one(job):
    fold, run_id, cfg, symbol, a, b, deposit, overrides, require_cache = job
    t0 = time.time()
    try:
        from python_bridge.loadtest.supervisor_worker import run_one_trial
        cfg = dict(cfg)
        cfg.update(overrides)
        res = run_one_trial(cfg, symbol, datetime.fromisoformat(a),
                            datetime.fromisoformat(b),
                            check_stop_out=True, truncate_at_stop_out=True,
                            use_ledger_sweep=True, enable_swap=True,
                            enable_commission=True, delay_min_ms=0,
                            delay_max_ms=0, account_leverage=500,
                            reference_deposit=deposit,
                            require_cache=require_cache)
        m = res.get("metrics", res) if isinstance(res, dict) else {}
        # РЯДОМ с metrics, не внутри - иначе пол не посчитается молча
        curves = ((res.get("hourly_curves") if isinstance(res, dict) else None)
                  or m.get("hourly_curves") or {})
        fl, mg = joint_curve(curves)
        return {"fold": fold, "run_id": run_id, "window": [a, b],
                "net_profit": round(float(m.get("net_profit") or 0.0), 2),
                "net_profit_liquidation": round(
                    float(m.get("net_profit_liquidation") or 0.0), 2),
                "worst_floating": round(min(fl), 2) if fl else None,
                "margin_peak": round(max(mg), 2) if mg else None,
                "curve_hours": len(fl),
                "trades": m.get("trades"),
                "stopped_out": bool(((res.get("stop_out") or {}).get("outcome")
                                     or {}).get("stopped_out")),
                "seconds": round(time.time() - t0, 1), "error": None}
    except Exception as e:                                  # noqa: BLE001
        return {"fold": fold, "run_id": run_id, "window": [a, b],
                "error": f"{type(e).__name__}: {str(e)[:200]}",
                "seconds": round(time.time() - t0, 1)}


def floor_block(rs, reserve_rule="so50"):
    """(sum, fmin, margin, floor, income/floor, FloorEstimate) or None.

    The estimate carries its own sample (T-024): a per-fold row is a
    floor over ONE window, the total row over all of them, and the two
    must never be quoted as if they were the same claim.

    Module level rather than nested inside report() so that instruments
    which resample these same leg rows (scripts/t156_bootstrap_floor.py)
    import THIS arithmetic instead of re-typing it.

    PAIRING (T-505, rv-shared-4 H2): the numerator and the floor are taken
    over ONE set of legs, and the floor is the JOINT floor of that set. It
    used to be the sum of net_liq over every leg against the single worst
    leg's floor, so five identical legs read five times the income/floor of
    one, and a leg without curves stayed in the numerator. Now:
      * a row without a floating value (or with an error) leaves the
        numerator too;
      * legs of ONE window (same fold and window) run side by side, so they
        are joined into one window row: worst floating and margin peak are
        SUMMED. The rows
        carry no hourly curves, so this assumes the worst hours coincide -
        an upper bound of the true joint floor, never below it;
      * different windows follow each other, so the floor over them stays
        what floor_from_windows makes of the window rows (worst floating,
        largest margin peak) - unchanged for one leg per window (t157
        joint rows, t164 per-symbol rows);
      * a row repeated with the same (fold, window, run_id) - a bootstrap path
        that drew one block twice (t156) - is a later window, not a
        concurrent leg.
    """
    from capital_floor import floor_from_windows
    good = [r for r in rs
            if not r.get("error") and r.get("worst_floating") is not None]
    groups, seen = {}, {}
    for r in good:
        w = tuple(r.get("window") or (None, None))
        f = r.get("fold")
        k = (f, w, r.get("run_id"))
        occ = seen.get(k, 0)
        seen[k] = occ + 1
        g = groups.setdefault((f, w, occ), {"window": list(w), "worst_floating": 0.0,
                                         "margin_peak": None})
        g["worst_floating"] += float(r["worst_floating"])
        if r.get("margin_peak") is not None:
            g["margin_peak"] = (g["margin_peak"] or 0.0) + float(r["margin_peak"])
    nl = [float(r["net_profit_liquidation"]) for r in good]
    try:
        est = floor_from_windows(list(groups.values()), reserve_rule=reserve_rule,
                                 obs_kind="OOS-окнам")
    except ValueError:
        return None
    floor = est.floor
    return (sum(nl), est.fmin, est.margin_peak, floor,
            (sum(nl) / floor if floor else float("nan")), est)


def report(rows, out_dir, reserve_rule, symbol, wf_name):
    ok = [r for r in rows if r.get("error") is None]
    lines = ["", f"ПУНКТ 1 ПЛАНКИ ВНЕ ВЫБОРКИ: {wf_name} ({symbol})",
             f"ног посчитано {len(ok)} из {len(rows)}", "",
             "фолд     ног      сумма net_liq   худшая плав.   пик маржи        ПОЛ   доход/пол"]

    def block(rs):
        return floor_block(rs, reserve_rule)

    for fold in sorted({r["fold"] for r in ok}):
        rs = [r for r in ok if r["fold"] == fold]
        b = block(rs)
        if b is None:
            lines.append(f"{fold:8s} {len(rs):>4}   КРИВЫХ НЕТ")
            continue
        s, f_, m_, fo, per, est = b
        lines.append(f"{fold:8s} {len(rs):>4} {s:>15,.0f} {f_:>14,.0f} "
                     f"{m_:>11,.0f} {fo:>10,.0f} {per:>11.2f}")

    b = block(ok) if ok else None
    if b:
        s, f_, m_, fo, per, est = b
        lines += ["", f"{'ВСЕ ФОЛДЫ':8s} {len(ok):>4} {s:>15,.0f} {f_:>14,.0f} "
                      f"{m_:>11,.0f} {fo:>10,.0f} {per:>11.2f}",
                  "", f"ВЫБОРКА ИТОГОВОГО ПОЛА (Т-024): {est.sample_text()}, "
                      f"фолдов {len({r['fold'] for r in ok})}"]
    so = [r for r in ok if r.get("stopped_out")]
    lines += ["", f"стоп-аутов: {len(so)}" + (f" -> {[r['run_id'] for r in so]}" if so else "")]
    lines += ["",
              "ЭТО ВЫХОДНЫЕ ОКНА: конфиги отбирались на IS-половине каждого фолда",
              "и здесь видят данные, которых при отборе не было. Тем и отличается",
              "от Т71/Т72/Т73, где чемпион меряется на своём же IS.",
              "",
              "ПОЛ = (|худшая плавающая| + доля пика маржи) x 1.25, правило so50.",
              "ОГОВОРКА Т38 в силе: худшая точка ОДНОГО реализованного пути",
              "недооценивает хвост. Оценка снизу, не гарантия."]
    text = "\n".join(lines)
    print(text, flush=True)
    with open(os.path.join(out_dir, "report.txt"), "w", encoding="utf-8") as f:
        f.write(text + "\n")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--wf", required=True, help="каталог walk-forward с wf_state.json")
    ap.add_argument("--symbol", required=True)
    ap.add_argument("--deposit", type=float, default=1000000.0)
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--top", type=int, default=0, help="сколько ног на фолд (0 = все)")
    ap.add_argument("--folds", type=int, default=0, help="сколько фолдов (0 = все); "
                                                        "для мини-прогона перед длинным")
    ap.add_argument("--set", action="append", dest="sets")
    ap.add_argument("--require-cache", action="store_true")
    ap.add_argument("--reserve-rule", default="so50")
    ap.add_argument("--out", default=None)
    a = ap.parse_args(argv)

    overrides = parse_set(a.sets)
    wf_dir = a.wf if os.path.isabs(a.wf) else os.path.join(ROOT, a.wf)
    state = json.load(open(os.path.join(wf_dir, "wf_state.json"), encoding="utf-8"))
    folds = state["folds"]

    jobs, missing = [], []
    for fold in sorted(folds)[:a.folds or None]:
        f = folds[fold]
        oos = f.get("oos")
        cat = (f.get("catalog") or "").replace("\\", "/")
        cat = cat if os.path.isabs(cat) else os.path.join(ROOT, cat)
        if not oos or not os.path.isdir(cat):
            continue
        top = f.get("is_top") or []
        for t in (top[:a.top] if a.top else top):
            cfg = load_config(cat, t["run_id"])
            if cfg is None:
                missing.append((fold, t["run_id"]))
                continue
            jobs.append((fold, t["run_id"], cfg, a.symbol, oos[0], oos[1],
                         a.deposit, overrides, a.require_cache))

    out_dir = (a.out if a.out else os.path.join("run_catalog",
               f"WF_FLOOR_OOS_{os.path.basename(wf_dir)}"))
    out_dir = out_dir if os.path.isabs(out_dir) else os.path.join(ROOT, out_dir)
    os.makedirs(out_dir, exist_ok=True)

    print(f"{os.path.basename(wf_dir)} ({a.symbol}): ног к счёту {len(jobs)}"
          + (f", конфигов не найдено {len(missing)}" if missing else ""), flush=True)
    print(f"переопределения: {overrides or '(нет)'}", flush=True)
    for fold in sorted({j[0] for j in jobs}):
        w = next(j for j in jobs if j[0] == fold)
        print(f"  {fold}: OOS {w[4]}..{w[5]}, ног {sum(1 for j in jobs if j[0] == fold)}",
              flush=True)

    import concurrent.futures as cf
    rows = []
    state_path = os.path.join(out_dir, "legs.json")
    with cf.ProcessPoolExecutor(max_workers=a.workers) as ex:
        for i, r in enumerate(ex.map(_one, jobs), 1):
            rows.append(r)
            json.dump(rows, open(state_path, "w", encoding="utf-8"),
                      ensure_ascii=False, indent=1)
            if r.get("error"):
                print(f"  [{i}/{len(jobs)}] ОШИБКА {r['fold']} {r['run_id']}: "
                      f"{r['error']}", flush=True)
            else:
                print(f"  [{i}/{len(jobs)}] {r['fold']} {r['run_id']}: "
                      f"net_liq {r['net_profit_liquidation']:>10,.0f} | "
                      f"плавающая {r['worst_floating'] or 0:>10,.0f} | "
                      f"маржа {r['margin_peak'] or 0:>8,.0f} | "
                      f"{r['seconds']:.0f} с", flush=True)
    report(rows, out_dir, a.reserve_rule, a.symbol, os.path.basename(wf_dir))
    return 0


if __name__ == "__main__":
    sys.exit(main())
