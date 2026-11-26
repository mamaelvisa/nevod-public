# -*- coding: utf-8 -*-
"""T5: the PLATEAU GATE - does a finalist sit on a wide mountain or on a
needle? (task list item, formalized 2026-08-06.)

An optimizer's best config is the best REALIZATION it happened to find,
and the sharper the peak, the more of that number is luck. The gate is
blunt: perturb every geometry axis of a shipped leg by +-N%, rerun, and
look at the WORST neighbour. A config whose neighbourhood collapses is
refused acceptance no matter how good its centre looks - because live
trading never lands exactly on the centre (spread, fills and the market's
own drift move you off it within weeks; see T10's edge half-life).

  python -X utf8 scripts/plateau_gate.py                # dispatch
  python -X utf8 scripts/plateau_gate.py --report
  python -X utf8 scripts/plateau_gate.py --legs EURCAD --perturb 10

WHAT IS AND IS NOT A FAILURE. A neighbour that the validator refuses
(mult_stop beyond max_open_orders, a level switch above the ladder cap -
see t11_cap_on_fx.clamp_ladder for how tangled this is) is NOT evidence
that the centre is fragile: it is a config that could never run at all.
Those are counted and reported separately, never folded into the verdict.
Conflating the two would fail healthy legs for the crime of living next
to arithmetic that does not typecheck.
"""
from __future__ import annotations

import argparse
import copy
import glob
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

LEGS_DIR = os.path.join(ROOT, "docs", "basket", "final")
CATALOG_BASE = os.path.join(ROOT, "run_catalog", "T5_PLATEAU")
DATE_FROM, DATE_TO = "2022-06-01", "2026-07-27"
DEPOSIT = 10_000

# Geometry axes only. Deliberately NOT max_open_orders/mult_stop: those are
# LADDER STRUCTURE, and moving one without retuning the switches above it
# produces an invalid config rather than a neighbour (T11, 2026-08-04).
# The plateau question is about the shape of the profit surface, not about
# whether the ladder can be rebuilt.
AXES = ("grid_step_base_pips", "take_proffit_base_pips", "multi_lots_factor_base")
SIDES = ("buy", "sell")

# The metric the lab actually deploys on: profit AFTER liquidating whatever
# is still hanging open. Plain net_profit would call a leg with a huge
# floating loss a winner.
METRIC = "net_profit_liquidation"

FLAGS = ["--interleaved", "--check-stop-out",
         "--enable-swap", "--enable-commission",
         "--delay-min-ms", "0", "--delay-max-ms", "0",
         "--account-leverage", "500", "--stop-out-level-percent", "50",
         "--reference-deposit", str(DEPOSIT), "--grace-period-days", "21"]


def catalog_for(date_from: str, date_to: str) -> str:
    """One catalog PER WINDOW.

    A single shared directory silently conflated them: the 3-month smoke
    run left 13 EURCAD cards, and the full-window campaign then reported
    "all cards present, nothing to do" and skipped that leg entirely -
    which would have put a 3-month EURCAD verdict in the same table as
    4-year GBPUSD/USDCAD verdicts (2026-08-06). Resume-by-card-existence is
    the right behaviour; the key just has to include the window.
    """
    return os.path.join(
        CATALOG_BASE,
        f"{date_from.replace('-', '')}_{date_to.replace('-', '')}")


def load_legs(only: list[str]) -> dict:
    legs = {}
    for p in sorted(glob.glob(os.path.join(LEGS_DIR, "*_final.json"))):
        name = os.path.basename(p).split("_")[0]
        if only and name not in only:
            continue
        legs[name] = json.load(open(p, encoding="utf-8"))
    return legs


def perturb(cfg: dict, axis: str, side: str, pct: float) -> dict | None:
    """One neighbour, or None if the axis is absent/zero.

    Integer axes (pips) move by at least ONE unit: a 10% nudge on a step of
    9 rounds back to 9 and would silently test the centre again, which
    reads as a perfectly flat plateau - the most dangerous possible false
    pass for this gate.
    """
    key = f"{axis}_{side}"
    v = cfg.get(key)
    if v in (None, 0):
        return None
    out = copy.deepcopy(cfg)
    if isinstance(v, int):
        # abs() belongs on the PERCENTAGE, not just the value: with a
        # negative pct the product went negative, max(1, -3) collapsed to
        # 1, and every downward neighbour moved by exactly one pip no
        # matter the requested size (-10% and -20% both gave 13 -> 12).
        # That biases the gate toward PASS - the dangerous direction.
        delta = max(1, round(abs(v) * abs(pct) / 100.0))
        out[key] = v + (delta if pct > 0 else -delta)
        if out[key] <= 0:
            return None
    else:
        out[key] = round(v * (1.0 + pct / 100.0), 6)
        if out[key] <= 0:
            return None
    return out


def validate(cfg: dict, symbol: str) -> list[str]:
    """Problems the engine's own validator sees, or [] if the config runs.

    `symbol` is SupervisorConfig's only required field and is stripped from
    the shipped leg files (dispatch_configs injects it per campaign), so it
    has to be put back here - without it every neighbour came back as
    "не собирается" and the first dry run refused to dispatch anything.
    That refusal was the tool working: an unrunnable neighbour must never
    be silently dropped into the fragility verdict.
    """
    try:
        from python_bridge.config import SupervisorConfig
        fields = SupervisorConfig.__dataclass_fields__
        kw = {k: v for k, v in cfg.items() if k in fields}
        kw.setdefault("symbol", symbol)
        c = SupervisorConfig(**kw)
        return list(c.validate() or [])
    except TypeError as e:
        return [f"не собирается: {e}"]
    except Exception as e:      # noqa: BLE001
        return [f"проверка сорвалась: {e!r}"]


def build_jobs(legs: dict, pcts: list[float]) -> tuple[dict, dict, dict]:
    """jobs {key: cfg}, plan {leg: [keys]}, invalid {key: [problems]}."""
    jobs, plan, invalid = {}, {}, {}
    for leg, cfg in legs.items():
        keys = [f"{leg}__center"]
        jobs[keys[0]] = copy.deepcopy(cfg)
        for axis in AXES:
            for side in SIDES:
                for pct in pcts:
                    for sign in (+1, -1):
                        n = perturb(cfg, axis, side, sign * pct)
                        if n is None:
                            continue
                        key = f"{leg}__{axis}_{side}_{'+' if sign > 0 else '-'}{pct:g}"
                        problems = validate(n, leg)
                        if problems:
                            invalid[key] = problems
                            continue
                        jobs[key] = n
                        keys.append(key)
        plan[leg] = keys
    return jobs, plan, invalid


def _metrics(card: dict) -> dict:
    m = card.get("payload") or card
    return m.get("metrics") or m


def _metric(card: dict) -> float | None:
    v = _metrics(card).get(METRIC)
    return float(v) if isinstance(v, (int, float)) else None


def _hanging(card: dict) -> tuple[float, float, bool]:
    """(realized net, floating on the still-open cycle, did it stop out).

    The gate has to tell two very different neighbours apart:
      * one that REALIZED losses - genuine fragility;
      * one whose realized profit is fine and whose whole deficit is a
        grid still hanging when the window was cut - an artifact of where
        the window ends, not a property of the config.
    The first smoke run made the distinction concrete: three EURCAD
    neighbours scored -1870..-2073 on net_liq while their realized net was
    +444..+493 and no side stopped out. The window simply ended mid-ladder,
    and a 10% nudge to the sell step moved the cycle boundaries enough to
    change whether it did.
    """
    m = _metrics(card)
    net = m.get("net_profit")
    fl = m.get("open_cycle_floating")
    so = (m.get("stop_out") or {}).get("outcome")
    return (float(net) if isinstance(net, (int, float)) else 0.0,
            float(fl) if isinstance(fl, (int, float)) else 0.0,
            so not in (None, "none", "None"))


def pd_days(a: str, b: str) -> int | None:
    """Window length in days, or None if the dates do not parse."""
    from datetime import datetime as _dt
    try:
        return (_dt.fromisoformat(b) - _dt.fromisoformat(a)).days
    except Exception:      # noqa: BLE001
        return None


def report(floor: float, catalog: str, args_from: str = "",
           args_to: str = "") -> None:
    cards = {}
    for p in glob.glob(os.path.join(catalog, "*.json")):
        cards[os.path.basename(p)[:-5]] = json.load(open(p, encoding="utf-8"))
    if not cards:
        print("карт нет - кампания ещё не отработала")
        return
    legs = sorted({k.split("__")[0] for k in cards})
    print(f"ПЛАТО-ТЕСТ (метрика {METRIC}, пол {floor:.0%} от центра)\n")
    print(f"{'нога':8} {'центр':>12} {'худший сосед':>14} {'доля':>7} "
          f"{'соседей':>8} {'вердикт':>10}")
    for leg in legs:
        c = _metric(cards.get(f"{leg}__center", {}))
        ns = {k: _metric(v) for k, v in cards.items()
              if k.startswith(f"{leg}__") and not k.endswith("__center")}
        ns = {k: v for k, v in ns.items() if v is not None}
        if c is None or not ns:
            print(f"{leg:8} {'нет центра' if c is None else 'нет соседей':>12}")
            continue
        worst_k = min(ns, key=lambda k: ns[k])
        worst = ns[worst_k]
        ratio = worst / c if c else float("nan")
        ok = c > 0 and worst > 0 and ratio >= floor
        net_w, float_w, so_w = _hanging(cards[worst_k])
        # a deficit that is ALL hanging grid, with realized profit intact
        # and no stop-out, is a cut-off artifact - do not call it fragility
        hanging = (not ok and not so_w and net_w > 0
                   and float_w < 0 and abs(float_w) > abs(worst) * 0.8)
        # A HANGING DEFICIT ON THE FULL WINDOW IS NOT AN ARTIFACT (2026-08-07).
        # The verdict was written for "the window was cut too early - rerun on
        # a longer one". On the full four years there is nothing left to
        # lengthen: the neighbour genuinely ends all available history with an
        # open loss, and no extra data will change that. Calling it an
        # artifact there teaches exactly the wrong lesson - that the number is
        # a measurement error rather than a permanent liability.
        long_window = (pd_days(args_from, args_to) or 0) >= 3 * 365
        verdict = ("ВИСЯК" if hanging and long_window else
                   "АРТЕФАКТ" if hanging else
                   "ПРОШЁЛ" if ok else "ОТКАЗ")
        print(f"{leg:8} {c:12.0f} {worst:14.0f} {ratio:6.0%} {len(ns):8d} "
              f"{verdict:>10}")
        if not ok:
            print(f"{'':8} худший: {worst_k.split('__')[1]}  "
                  f"(реализовано {net_w:+.0f}, висит {float_w:+.0f}, "
                  f"стоп-аут: {'да' if so_w else 'нет'})")
        # the plateau itself: how tight is the bulk of the neighbourhood
        vals = sorted(ns.values())
        mid = vals[len(vals) // 2]
        band = [v for v in vals if c and abs(v - c) <= abs(c) * 0.1]
        print(f"{'':8} в пределах +-10% от центра: {len(band)} из {len(ns)}, "
              f"медиана соседа {mid:.0f}")
    print("\nчитать: ОТКАЗ = профит держится на конкретной точке, а не на "
          "области.\nВИСЯК = весь минус худшего соседа это НЕЗАКРЫТАЯ сетка "
          "при целой реализованной прибыли и без стоп-аута, И ОКНО УЖЕ "
          "ПОЛНОЕ (>=3 лет): удлинять нечего, это не погрешность замера, а "
          "ПОСТОЯННАЯ ответственность конфигурации.\nАРТЕФАКТ = то же самое, "
          "но на КОРОТКОМ окне - там перезапуск на полном может всё "
          "изменить.\nЖивая торговля никогда не попадает в центр: спред, "
          "исполнение и дрейф рынка сносят с него за недели (Т10).")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--report", action="store_true")
    ap.add_argument("--legs", nargs="*", default=[])
    ap.add_argument("--perturb", default="10",
                    help="comma list of percentages, e.g. '10,20'")
    ap.add_argument("--floor", type=float, default=0.5,
                    help="worst neighbour must keep this share of the "
                         "centre's metric to pass (default 0.5)")
    ap.add_argument("--per-worker-gb", type=float, default=15.0,
                    help="a full-window FX leg WITH the ADX layer measured "
                         "12-26 GB (2026-08-05 OOM), not the 3.5 GB a "
                         "cached interleaved run suggests")
    ap.add_argument("--from", dest="date_from", default=DATE_FROM,
                    help="window start - a SHORT window is how you smoke-test "
                         "the dispatch path in minutes instead of finding a "
                         "worker-flag typo after an overnight run")
    ap.add_argument("--to", dest="date_to", default=DATE_TO)
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    catalog = catalog_for(args.date_from, args.date_to)
    if args.report:
        if not os.path.isdir(catalog):
            # loud, not empty: silently reporting on the wrong window is
            # exactly what the per-window catalog exists to prevent
            have = sorted(os.path.basename(d) for d in
                          glob.glob(os.path.join(CATALOG_BASE, "*"))
                          if os.path.isdir(d))
            sys.exit(f"нет карт для окна {args.date_from}..{args.date_to}. "
                     f"Посчитанные окна: {have or 'нет ни одного'}")
        print(f"(окно {args.date_from}..{args.date_to})")
        report(args.floor, catalog, args.date_from, args.date_to)
        return

    pcts = [float(x) for x in args.perturb.split(",")]
    legs = load_legs(args.legs)
    if not legs:
        sys.exit(f"нет ног в {LEGS_DIR}")
    jobs, plan, invalid = build_jobs(legs, pcts)

    print(f"[T5] ног {len(legs)}, задач {len(jobs)} "
          f"({len(jobs) - len(legs)} соседей), отсеяно валидатором "
          f"{len(invalid)}")
    for leg in plan:
        print(f"  {leg}: {len(plan[leg]) - 1} соседей")
    if invalid:
        print("  НЕ ТЕСТИРУЕМЫЕ соседи (конфиг невалиден - это НЕ хрупкость):")
        for k, why in list(invalid.items())[:6]:
            print(f"    {k}: {why[0][:80]}")
        if len(invalid) > 6:
            print(f"    ... ещё {len(invalid) - 6}")
    if args.dry_run:
        return

    os.makedirs(catalog, exist_ok=True)
    from python_bridge.fleet_policy import target_workers
    from python_bridge.study import dispatch_configs
    from scripts.fleet import sample_farm, sample_local

    rem = target_workers(sample_farm(), args.per_worker_gb, cap=8)
    loc = target_workers(sample_local(), args.per_worker_gb, cap=4)
    # .available, NOT .target - target is the host's TOTAL ceiling, and
    # asking for it while other campaigns are already running is how an
    # 8-core box ended up at load 14 (2026-08-06)
    print(f"[T5] свободных слотов: ферма {rem.available} из {rem.target} "
          f"({rem.limited_by}), локально {loc.available} из {loc.target} "
          f"({loc.limited_by})", flush=True)

    # ONE BATCH FOR ALL LEGS, not one campaign per leg (2026-08-06). Legs
    # used to be dispatched sequentially, so a single pathological neighbour
    # blocked everything behind it: EURCAD's `grid_step_sell_+10` ran for
    # three hours - genuinely computing, not hung, a wide sell step produces
    # rare but very deep cycles - while 26 jobs of GBPUSD and USDCAD waited
    # on a leg that was 12/13 done. Head-of-line blocking, and the 4-hour
    # job timeout sets how bad it can get.
    #
    # run_jobs accepts per-job __symbol__ (multi-symbol batch), so every
    # neighbour of every leg goes into one queue and the slow one only
    # occupies its own worker.
    all_jobs = {}
    for leg, keys in plan.items():
        for k in keys:
            if k not in jobs:
                continue
            cfg = dict(jobs[k])
            cfg["__symbol__"] = leg
            all_jobs[k] = cfg
    first_leg = next(iter(plan))
    dispatch_configs("t5_plateau", all_jobs, first_leg,
                     args.date_from, args.date_to,
                     FLAGS, catalog,
                     mem_per_worker_mb=args.per_worker_gb * 1000,
                     remote_max_workers=max(1, rem.available),
                     local_cap=max(0, loc.available),
                     local_per_worker_gb=args.per_worker_gb,
                     job_timeout=14400)
    print(f"[T5] отправлено одним пакетом: {len(all_jobs)} заданий по "
          f"{len(plan)} ногам", flush=True)


if __name__ == "__main__":
    main()
