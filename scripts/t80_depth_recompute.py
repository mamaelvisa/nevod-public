# -*- coding: utf-8 -*-
"""Т80/Ш2: rebuild the depth-toxicity base on the CURRENT engine.

WHY THIS EXISTS. t80_depth_stats.py reads catalog cards and answers
P(hang | basket reached knee d) - the statistic the operator picks the knee k
from. Every card behind the published table was computed BEFORE the two core
changes of 13-14.08 (symbol trading sessions from the specification; spread
cooldown 30 -> 60 s), which is why 43 gold catalogs carry _T82_CAVEAT.

AND A SECOND CONTAMINANT THE CAVEAT DOES NOT COVER - measured, not assumed:
all 806 cards behind the table (336 XAUUSD + 221 EURCAD + 249 GBPJPY) carry
`vol_candle_max_size = 15`, 100% of them, while the production bot has that
filter ABOLISHED (operator, 13.08). On gold the filter is not a detail: with
it the real EA does 54 trades in three weeks (paralysis) and the short side
digs -97.7k instead of -122.9k. A knee chosen from a filter-15 basket
population is a knee for a strategy that does not trade in production. Hence
--set: the table can be rebuilt at the card's own parameters (engine effect
alone) or at the production parameters (the decision-relevant one), and the
two can be differenced instead of argued about.

WHAT IT DOES. For every source card: take ITS OWN config, symbol, window and
deposit, apply --set overrides, replay on the current engine, and write a
minimal card carrying cycles[] into --out. The result is directly readable by
    python -X utf8 scripts/t80_depth_stats.py --cards run_catalog/<OUT>

Parameters are carried over from the card rather than re-declared, because
the last session burned hours on three "engine defects" that were all just
the two sides running different settings. The manifest records the effective
set for both sides so the next comparison starts from a fingerprint.

    # pilot: same parameters as the cards, engine effect alone
    python -X utf8 scripts/t80_depth_recompute.py --sample 4 --workers 8 \
        --out run_catalog/T80_DEPTH_V2_vc15
    # production strategy: candle filter off
    python -X utf8 scripts/t80_depth_recompute.py --set vol_candle_max_size=0 \
        --workers 10 --out run_catalog/T80_DEPTH_V2_vc0
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import random
import sys
import time
from datetime import datetime

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

# The same three instruments t80_depth_stats.py quotes the table for.
DEFAULT_SOURCES = [
    os.path.join("run_catalog", "T42_XAUUSD_1M"),
    os.path.join("run_catalog", "T3_EURCAD"),
    os.path.join("run_catalog", "T13R_GBPJPY"),
]

# Fields worth printing on both sides of any future comparison. Not a filter -
# a fingerprint, so a silent divergence is visible before the numbers are.
FINGERPRINT = ("vol_candle_max_size", "max_spread", "max_spread_stop_trading_timing",
               "guard_close_all_by_drawdown_money", "close_basket_at_level",
               "max_open_orders_base_buy", "max_open_orders_base_sell")


def parse_set(items):
    """['field=value', ...] -> {'field': value} with int/float/str coercion."""
    out = {}
    for it in items or []:
        if "=" not in it:
            raise SystemExit(f"--set {it!r}: ожидаю ПОЛЕ=ЗНАЧЕНИЕ")
        field, value = it.split("=", 1)
        field, value = field.strip(), value.strip()
        try:
            out[field] = int(value)
        except ValueError:
            try:
                out[field] = float(value)
            except ValueError:
                out[field] = value
    return out


def discover(sources, run_id=None):
    """Every card that actually carries python cycles, with its own window.

    Cycles are NOT retained: the full base is 2.5 million baskets across 806
    cards (1.3 GB of JSON), and every retained cycle would also be pickled
    into a pool worker that has no use for it. The old cycles are re-read from
    disk, one card at a time, only if --mirror-old asks for them.

    A card without cycles contributes nothing to the depth table, and a card
    without a period cannot be replayed on its own window - both are skipped
    loudly in the manifest rather than silently.
    """
    cards, skipped = [], []
    for src in sources:
        for p in sorted(glob.glob(os.path.join(ROOT, src, "**", "*.json"), recursive=True)):
            base = os.path.basename(p)
            if run_id and run_id not in base:
                continue
            try:
                with open(p, encoding="utf-8") as f:
                    doc = json.load(f)
            except Exception:                                  # noqa: BLE001
                continue
            if doc.get("kind") != "run" or not isinstance(doc.get("config"), dict):
                continue
            tr = next((t for t in (doc.get("test_runs") or [])
                       if t.get("engine") != "mt5" and (t.get("cycles") or [])), None)
            if tr is None:
                continue
            period = tr.get("period")
            if not (isinstance(period, list) and len(period) == 2):
                skipped.append((p, "нет period"))
                continue
            cyc = tr["cycles"]
            cards.append({
                "path": p, "source": src,
                "run_id": doc.get("run_id") or base.split("_")[-1].split(".")[0],
                "symbol": doc.get("symbol"),
                "period": period,
                "deposit": tr.get("deposit"),
                "ledger_sweep": bool(tr.get("ledger_sweep")),
                "config": doc["config"],
                "old_count": len(cyc),
                "old_hangs": sum(1 for c in cyc if not c.get("closed")),
                "old_net": tr.get("net_profit"),
                "old_liq": tr.get("net_profit_liquidation"),
                "old_trades": tr.get("trades"),
            })
            del doc, tr, cyc
    return cards, skipped


def mirror_old_card(card, old_dir):
    """Re-read one source card and write its ORIGINAL cycles into old_dir.

    The point of the mirror is that both tables are computed over the SAME
    set of cards. Comparing a fresh sample against the whole old catalog is
    the asymmetry that cost the last session four false conclusions.
    """
    dest = os.path.join(old_dir, f"{card['symbol']}_{card['run_id']}.json")
    if os.path.exists(dest):
        return
    with open(card["path"], encoding="utf-8") as f:
        doc = json.load(f)
    tr = next(t for t in doc["test_runs"]
              if t.get("engine") != "mt5" and (t.get("cycles") or []))
    write_card(old_dir,
               {"run_id": card["run_id"], "symbol": card["symbol"],
                "period": card["period"], "trades": tr.get("trades"),
                "net_profit": tr.get("net_profit"),
                "net_profit_liquidation": tr.get("net_profit_liquidation"),
                "cycles": tr["cycles"]},
               card["config"])


def _one(job):
    """Replay one card on its own window. Never raises into the pool."""
    card, overrides = job
    t0 = time.time()
    try:
        from python_bridge.loadtest.supervisor_worker import run_one_trial
        cfg = dict(card["config"])
        unknown = [k for k in overrides if k not in cfg]
        cfg.update(overrides)
        a, b = card["period"]
        res = run_one_trial(cfg, card["symbol"],
                            datetime.fromisoformat(a), datetime.fromisoformat(b),
                            check_stop_out=True, truncate_at_stop_out=True,
                            use_ledger_sweep=card["ledger_sweep"],
                            enable_swap=True, enable_commission=True,
                            delay_min_ms=0, delay_max_ms=0, account_leverage=500,
                            use_interleaved=False,
                            reference_deposit=card["deposit"])
        m = res.get("metrics", res) if isinstance(res, dict) else {}
        # CYCLES LIVE BESIDE metrics, NOT INSIDE IT (supervisor_worker.py:819
        # returns them at the payload's top level, next to "hourly_curves").
        # Reading them from metrics returns an empty list on a run that traded
        # 11 810 times - measured 14.08, and it cost a whole pilot arm. The
        # same mistake is live in config_ab.py:112, where `open_baskets` is
        # therefore always 0. Fall back to metrics only so a future payload
        # shape change cannot silently zero this again.
        cyc = (res.get("cycles") if isinstance(res, dict) else None)
        if not cyc:
            cyc = m.get("cycles") or []
        trades = m.get("trades")
        # A run that traded but reports no baskets is a broken instrument, not
        # a quiet quarter. Say so in the row rather than write a zero card.
        silent_zero = bool(trades) and not cyc
        return {"run_id": card["run_id"], "symbol": card["symbol"],
                "period": card["period"], "config": cfg,
                "unknown_fields": unknown,
                "trades": trades,
                "net_profit": m.get("net_profit"),
                "net_profit_liquidation": m.get("net_profit_liquidation"),
                "cycles": cyc,
                "silent_zero": silent_zero,
                "seconds": round(time.time() - t0, 1),
                "error": ("корзин 0 при trades=%s - пустой прибор, карточка не пишется"
                          % trades) if silent_zero else None}
    except Exception as e:                                     # noqa: BLE001
        return {"run_id": card["run_id"], "symbol": card["symbol"],
                "period": card["period"],
                "error": f"{type(e).__name__}: {str(e)[:300]}",
                "seconds": round(time.time() - t0, 1)}


def write_card(out_dir, rec, config):
    """A minimal card in the shape t80_depth_stats.py reads."""
    doc = {"schema_version": 1, "kind": "run", "run_id": rec["run_id"],
           "symbol": rec["symbol"], "config": config,
           "test_runs": [{"engine": "python", "period": rec["period"],
                          "trades": rec.get("trades"),
                          "net_profit": rec.get("net_profit"),
                          "net_profit_liquidation": rec.get("net_profit_liquidation"),
                          "cycles": rec.get("cycles") or []}]}
    path = os.path.join(out_dir, f"{rec['symbol']}_{rec['run_id']}.json")
    with open(path, "w", encoding="utf-8") as f:
        json.dump(doc, f, ensure_ascii=False)
    return path


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--cards", action="append", help="каталог-источник (можно несколько)")
    ap.add_argument("--run-id", help="ограничиться карточками с этим run_id")
    ap.add_argument("--set", action="append", dest="sets",
                    help="ПОЛЕ=ЗНАЧЕНИЕ поверх конфига карточки (можно несколько)")
    ap.add_argument("--sample", type=int, default=0,
                    help="взять N карточек НА ИСТОЧНИК случайно (0 = все)")
    ap.add_argument("--seed", type=int, default=80,
                    help="зерно выборки: одно и то же зерно даёт ту же выборку "
                         "в обоих плечах - иначе сравниваются разные корзины")
    ap.add_argument("--workers", type=int, default=8)
    ap.add_argument("--out", required=True)
    ap.add_argument("--mirror-old", action="store_true",
                    help="положить рядом (--out + _OLD) карточки-источники этой же "
                         "выборки, чтобы таблица считалась на одной и той же базе")
    a = ap.parse_args(argv)

    overrides = parse_set(a.sets)
    sources = a.cards or DEFAULT_SOURCES
    print(f"ищу карточки в: {', '.join(sources)}", flush=True)
    cards, skipped = discover(sources, a.run_id)
    if not cards:
        raise SystemExit("карточек с циклами не найдено")

    if a.sample:
        rng = random.Random(a.seed)
        picked = []
        no_op = []
        for src in sources:
            pool = sorted([c for c in cards if c["source"] == src],
                          key=lambda c: c["run_id"])
            if len(pool) <= a.sample:
                no_op.append((src, len(pool)))
                picked += pool
            else:
                picked += rng.sample(pool, a.sample)
        # ЗАПРОШЕННОЕ ПРОТИВ ФАКТИЧЕСКОГО, ВСЕГДА (T-097). --sample считается
        # НА ИСТОЧНИК, и это написано в справке - но 16.08 план T-025 прочёл
        # `--sample 180` как "180 карточек всего", получил 540 и вместо 2.5
        # часов заплатил 15.5. Инструмент при этом не соврал ни разу: он честно
        # напечатал "к счёту 540". Молчал он о другом - об АРИФМЕТИКЕ, из
        # которой эти 540 взялись, и именно её теперь видно без счёта в уме.
        print(f"выборка: --sample {a.sample} НА ИСТОЧНИК x {len(sources)} "
              f"источников = {len(picked)} карточек "
              f"(пригодных, с циклами, было {len(cards)})", flush=True)
        if no_op:
            for src, n in no_op:
                print(f"   !! {src}: в источнике {n} карточек, это НЕ больше "
                      f"{a.sample} - взяты ВСЕ, отбора не было", flush=True)
        cards = picked

    out_dir = os.path.join(ROOT, a.out) if not os.path.isabs(a.out) else a.out
    os.makedirs(out_dir, exist_ok=True)
    old_dir = out_dir + "_OLD"
    if a.mirror_old:
        os.makedirs(old_dir, exist_ok=True)

    by_src = {}
    for c in cards:
        by_src.setdefault(c["source"], []).append(c)
    print(f"к счёту {len(cards)} карточек:", flush=True)
    for src, lst in by_src.items():
        vc = sorted({c["config"].get("vol_candle_max_size") for c in lst})
        print(f"  {src:36s} {len(lst):>4}  vol_candle в источнике {vc}", flush=True)
    print(f"переопределения: {overrides or '(нет - параметры карточки как есть)'}", flush=True)
    if skipped:
        print(f"пропущено без period: {len(skipped)}", flush=True)

    if a.mirror_old:
        for c in cards:
            mirror_old_card(c, old_dir)
        print(f"зеркало старых карточек: {len(cards)} -> {old_dir}", flush=True)

    todo = []
    for c in cards:
        dest = os.path.join(out_dir, f"{c['symbol']}_{c['run_id']}.json")
        if os.path.exists(dest):
            continue
        # the pool worker needs the config and the window, nothing else
        todo.append(({k: c[k] for k in
                      ("run_id", "symbol", "period", "deposit",
                       "ledger_sweep", "config")}, overrides))
    print(f"уже посчитано {len(cards) - len(todo)}, осталось {len(todo)}", flush=True)

    manifest = {"started_at": datetime.utcnow().isoformat() + "Z",
                "sources": sources, "overrides": overrides,
                "sample": a.sample, "seed": a.seed,
                "cards": [{"run_id": c["run_id"], "symbol": c["symbol"],
                           "period": c["period"], "source": c["source"],
                           "old_count": c["old_count"], "old_hangs": c["old_hangs"],
                           "old_net": c["old_net"], "old_liq": c["old_liq"]}
                          for c in cards],
                "fingerprint": {k: sorted({repr(c["config"].get(k, "<нет>"))
                                           for c in cards})
                                for k in FINGERPRINT},
                "rows": []}
    man_path = os.path.join(out_dir, "manifest.json")

    import concurrent.futures as cf
    t0 = time.time()
    ok = fail = 0
    with cf.ProcessPoolExecutor(max_workers=a.workers) as ex:
        for i, rec in enumerate(ex.map(_one, todo), 1):
            if rec.get("error"):
                fail += 1
                print(f"  [{i}/{len(todo)}] ОШИБКА {rec['symbol']} {rec['run_id']}: "
                      f"{rec['error']}", flush=True)
            else:
                ok += 1
                write_card(out_dir, rec, rec["config"])
                # ДВЕ РАЗНЫЕ ВЕЛИЧИНЫ, И ОБЕ НАЗВАНЫ СВОИМ ИМЕНЕМ (T-097).
                # Раньше здесь печаталось "висяков" по признаку `not closed`,
                # а это корзины, ЖИВЫЕ на конце окна: их структурно по одной на
                # сторону, то есть ровно 2 на карточку почти всегда. Анализ
                # (hang_birth) зовёт висяком СОВСЕМ другое - упор в потолок
                # лестницы, `levels >= max_open_orders` своей стороны, - и их
                # порядка 4.3 на карточку. С этой колонки 16.08 сняли оценку
                # мощности для T-025 и занизили её примерно вдвое.
                cfg_r = rec.get("config") or {}
                caps = {1: cfg_r.get("max_open_orders_base_buy"),
                        -1: cfg_r.get("max_open_orders_base_sell")}
                open_at_end = sum(1 for c in rec["cycles"] if not c.get("closed"))
                hangs = sum(
                    1 for c in rec["cycles"]
                    if (caps.get(int(c.get("direction") or 0))
                        and int(c.get("levels") or 0)
                        >= int(caps[int(c.get("direction") or 0)])))
                if rec.get("unknown_fields"):
                    print(f"  !! полей нет в конфиге: {rec['unknown_fields']}", flush=True)
                print(f"  [{i}/{len(todo)}] {rec['symbol']} {rec['run_id']} "
                      f"{rec['period'][0]}..{rec['period'][1]}  корзин "
                      f"{len(rec['cycles']):>6,}  упор_в_потолок {hangs:>3}  "
                      f"живых_в_конце {open_at_end:>2}  "
                      f"{rec['seconds']:.0f} с", flush=True)
            manifest["rows"].append({k: v for k, v in rec.items() if k != "cycles"
                                     and k != "config"})
            with open(man_path, "w", encoding="utf-8") as f:
                json.dump(manifest, f, ensure_ascii=False, indent=1)

    manifest["finished_at"] = datetime.utcnow().isoformat() + "Z"
    manifest["seconds_total"] = round(time.time() - t0, 1)
    with open(man_path, "w", encoding="utf-8") as f:
        json.dump(manifest, f, ensure_ascii=False, indent=1)
    print(f"\nготово за {time.time() - t0:.0f} с: {ok} ок, {fail} ошибок", flush=True)
    print(f"-> {out_dir}", flush=True)
    if a.mirror_old:
        print(f"-> {old_dir}  (та же выборка, старые карточки)", flush=True)
    print("\nтаблица:\n"
          f"  python -X utf8 scripts/t80_depth_stats.py --cards {a.out}", flush=True)
    return 0 if fail == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
