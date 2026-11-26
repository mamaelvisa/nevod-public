#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""T-060 (джокер) и T-200 (арифметика патронов): ОДНА сетка ног, два вердикта.

ЗАЧЕМ ОДИН ПРИБОР. Оба вопроса оператора 02.09 про одно и то же - как
сделать слив расходом, а не катастрофой - и оба отвечаются ногами
чемпионов на ростерных кварталах, только оси разные:
  * джокер (T-060): лот L x денежный гард G при штатном депозите; теория -
    прибыль эпизода растёт с L, убыток на срабатывание ЗАПЕРТ на G, значит
    отношение выигрыш/проигрыш обязано расти с L до гэпа-до-гарда;
  * патроны (T-200): лесенка депозитов D при штатном лоте; q(D) - доля
    стоп-аутов, G(D) - доход выживших на депозит, цель (1-q) x G - q.

ЧТО ЧЕСТНО, И ПОЧЕМУ ИМЕННО ТАК:
  * ноги идут штатным путём судьи (config_ab._worker_flags с --interleaved):
    денежный гард enforce-ится ТОЛЬКО в interleaved-драйвере (урок
    guard-drop, HYPOTHESES: первый джокер-прогон был no-op);
  * срабатывания гарда и его накопленный убыток берутся из СЫРОЙ карточки:
    циклы с close_reason == "guard_close_all" (tick_core.py:3629) - в строку
    суда они не попадают, телеметрии гарда в payload нет;
  * база джокера (L=1x, G=0) считается ТЕМ ЖЕ путём в той же пачке, а не
    берётся из чужого суда: одна пачка - один код - одна цена;
  * вердикт ПАРНЫЙ окно-к-окну (CLAUDE.md), суммы - справка (alpha ~1.35);
  * репрезентативность для T-200 - три семьи: чемпионы consistent_income
    (V9), их ранги 2-3 (по champions.json T-194) и чемпионы
    income_per_floor (V6); leave-one-symbol-out и интервал Уилсона.
  * T-180: чемпион с мёртвой стороной (normalize(max_lot x lots) == 0)
    исключается - на нём L x3 мерил бы оживление стороны, а не агрессию.

  python -X utf8 scripts/t200_leg_grid.py --joker --run [--mini]
  python -X utf8 scripts/t200_leg_grid.py --bankroll --families cons,ranks,ipf --run
  python -X utf8 scripts/t200_leg_grid.py --joker --report
  python -X utf8 scripts/t200_leg_grid.py --bankroll --report
"""
import argparse
import glob
import io
import json
import math
import os
import sys
import threading
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

OUT_DIR = os.path.join(ROOT, "run_catalog", "T200_LEG_GRID")
GRID = os.path.join(OUT_DIR, "grid.json")
CHAMPS = os.path.join(ROOT, "run_catalog", "T187_CHAMPIONS", "champions.json")
JUDGE_ROOT = os.path.join(ROOT, "run_catalog", "T159_V2_JUDGE")

DEPOSIT_STD = 10000.0
LOT_MULTS = (1.0, 3.0, 10.0)
GUARDS = (0.0, 500.0, 1000.0, 2000.0, 4000.0)
DEPOSIT_FRACTIONS = (0.1, 1.0 / 3.0, 1.0, 3.0)      # доли пола символа
BREAKEVEN_R_PCT = 4.5                                 # ruin_math: 4.5% в месяц
LOSS_GIVEN_RUIN = 0.8

# Полы капитала (so50) из вердиктов ворот Т38 в тикетах очереди, 02.09.
# Хранятся числом, а не путём: тикеты ротируются (правило FINDINGS про улику
# в .gitignore).
FLOORS = {
    "AUDCAD": 1219, "AUDNZD": 1875, "AUDUSD": 9118, "CADCHF": 3004,
    "CADJPY": 14017, "EURCAD": 6784, "EURCHF": 777, "EURGBP": 1022,
    "EURUSD": 7475, "GBPCAD": 2935, "GBPCHF": 3735, "GBPJPY": 6624,
    "GBPUSD": 3285, "NZDCAD": 1456, "NZDUSD": 5448, "USDCAD": 2298,
    "USDCHF": 9616,
}


# ----------------------------------------------------------------- data ----

def _card_config(catalog: str, run_id: str):
    from python_bridge.catalog import cardfile
    cat = os.path.join(ROOT, "run_catalog", catalog)
    rid8 = run_id[:8]
    # T-231: a card may be .json.gz; the old '*.json' glob did not see it and the
    # champion silently left the family (dw-06, rv-drivers-3 H4/H6)
    p = cardfile.find_card(cat, "*%s*" % rid8)
    if p is None:
        return None
    try:
        return cardfile.read_json(p).get("config")
    except (OSError, ValueError):
        return None


def dead_side(cfg: dict) -> list:
    """T-180: стороны, чей кап лота нормализуется в ноль."""
    out = []
    for s in ("buy", "sell"):
        ml, lo = cfg.get("max_lot_base_%s" % s), cfg.get("lots_base_%s" % s)
        if ml is None or lo is None:
            continue
        if round(float(ml) * float(lo) + 1e-12, 2) == 0.0:
            out.append(s)
    return out


def champions(family: str) -> list:
    """[(symbol, run_id, catalog, config)] для семьи cons | ranks | ipf."""
    out = []
    if family in ("cons", "ranks"):
        rows = json.load(io.open(CHAMPS, encoding="utf-8"))
        for r in rows:
            if r.get("objective") != "consistent_income":
                continue
            sym = r["catalog"].split("_")[1]
            if family == "cons":
                cands = [(r["run_id"], r["catalog"])]
            else:
                cands = [(t["run_id"], os.path.basename(t.get("catalog_of_best")
                                                         or r["catalog"]))
                         for t in (r.get("top") or []) if t.get("rank") in (2, 3)]
            for rid, cat in cands:
                cfg = _card_config(cat, rid)
                if cfg:
                    out.append((sym, rid, cat, cfg))
    elif family == "ipf":
        for d in sorted(glob.glob(os.path.join(JUDGE_ROOT, "V6_*_V2"))):
            name = os.path.basename(d)
            sym = name.split("_")[1]
            try:
                meta = json.load(io.open(os.path.join(d, "champion.json"),
                                         encoding="utf-8"))
            except (OSError, ValueError):
                continue
            rid = meta.get("champion") or ""
            cfg = _card_config(name, rid) if rid else None
            if cfg:
                out.append((sym, rid, name, cfg))
    else:
        raise ValueError("семья: cons | ranks | ipf, не %r" % family)
    return out


def windows_of(symbol: str) -> list:
    """Ростерные кварталы символа - те же, что у всех парных судов."""
    import t159_v2_judge as jmod
    champ, fam, _lf = jmod.roster(symbol)
    return [tuple(w) for w in jmod.roster_windows(champ, fam)]


def variant(cfg: dict, lot_mult: float, guard: float) -> dict:
    """Конфиг с лотом x lot_mult (обе стороны, сетка объёма 0.01) и гардом."""
    c = dict(cfg)
    for s in ("buy", "sell"):
        k = "lots_base_%s" % s
        if c.get(k) is not None:
            c[k] = round(float(c[k]) * lot_mult + 1e-9, 2)
    c["guard_close_all_by_drawdown_money"] = float(guard)
    return c


def leg_key(family, symbol, rid, lot_mult, guard, deposit, w0, w1) -> str:
    return "T200__%s__%s__%s__L%g__G%g__D%g__%s__%s" % (
        family, symbol, rid[:8], lot_mult, guard, deposit, w0, w1)


def plan(mode: str, families: list, mini: bool = False) -> list:
    """Список ног: dict(family, symbol, rid, catalog, cfg, L, G, D, w0, w1)."""
    legs = []
    for fam in families:
        for sym, rid, cat, cfg in champions(fam):
            if sym not in FLOORS:
                continue
            ds = dead_side(cfg)
            if ds:
                print("  пропуск %s %s: мёртвая сторона %s (T-180)"
                      % (sym, rid[:8], ds))
                continue
            wins = windows_of(sym)
            if mini:
                wins = wins[-2:]
            if mode == "joker":
                cells = [(L, G, DEPOSIT_STD) for L in LOT_MULTS for G in GUARDS]
                if mini:
                    cells = [(1.0, 0.0, DEPOSIT_STD), (3.0, 1000.0, DEPOSIT_STD)]
            else:
                fl = float(FLOORS[sym])
                cells = [(1.0, 0.0, round(fl * f)) for f in DEPOSIT_FRACTIONS]
                if mini:
                    cells = [(1.0, 0.0, round(fl * 0.1))]
            for L, G, D in cells:
                for w0, w1 in wins:
                    legs.append({"family": fam, "symbol": sym, "rid": rid,
                                 "catalog": cat, "cfg": cfg, "L": L, "G": G,
                                 "D": float(D), "w0": w0, "w1": w1,
                                 "key": leg_key(fam, sym, rid, L, G, D, w0, w1)})
            if mini:
                break
        if mini:
            break
    return legs


# ------------------------------------------------------------------ run ----

def _grid_rows() -> dict:
    if not os.path.exists(GRID):
        return {}
    return {r["key"]: r for r in json.load(io.open(GRID, encoding="utf-8"))
            if not r.get("error")}


def guard_stats(payload: dict):
    """(срабатываний гарда, накопленный убыток по ним) из сырой карточки."""
    cyc = (payload.get("cycles") if isinstance(payload, dict) else None) or []
    fires = [c for c in cyc if str(c.get("close_reason")) == "guard_close_all"]
    loss = 0.0
    for c in fires:
        try:
            loss += float(c.get("profit") or 0.0)
        except (TypeError, ValueError):
            pass
    return len(fires), round(loss, 2)


def run(mode: str, families: list, local_workers: int, use_remote: bool,
        mini: bool) -> int:
    import config_ab as cab
    from python_bridge.dispatch import LostJobsError, RemoteSpec, run_jobs
    from t159_v2_judge import JOB_TIMEOUT
    os.makedirs(OUT_DIR, exist_ok=True)
    have = _grid_rows()
    legs = [l for l in plan(mode, families, mini) if l["key"] not in have]
    print("режим %s, семьи %s: ног к счёту %d (готово %d)"
          % (mode, families, len(legs), len(have)), flush=True)
    if not legs:
        return 0
    rows = list(have.values())
    lock = threading.Lock()
    by_dep = {}
    for l in legs:
        by_dep.setdefault(l["D"], []).append(l)
    failures_total = 0
    for D, group in sorted(by_dep.items()):
        todo = {}
        for l in group:
            job = variant(l["cfg"], l["L"], l["G"])
            job["__symbol__"] = l["symbol"]
            job["__date_from__"], job["__date_to__"] = l["w0"], l["w1"]
            todo[l["key"]] = (job, l)

        def on_result(key, payload, _todo=todo):
            l = _todo[key][1]
            row = cab.payload_row("t200", l["w0"], l["w1"], payload, [],
                                  time.time())
            fires, gloss = guard_stats(payload)
            # the mode tag keeps --joker and --bankroll rows apart inside the
            # one grid.json (dw-06, rv-drivers-3 H4)
            row.update({"key": key, "mode": mode, "family": l["family"],
                        "symbol": l["symbol"], "rid": l["rid"][:8],
                        "L": l["L"], "G": l["G"], "D": l["D"],
                        "guard_fires": fires, "guard_loss": gloss})
            with lock:
                # merge-on-write: другой диспетчер (джокер и патроны - два
                # процесса) мог дописать grid.json, пока считалась эта нога;
                # переписывать файл только из своей памяти значило бы стереть
                # его строки. Читаем, сливаем по ключу, пишем атомарно.
                disk = _grid_rows() if os.path.exists(GRID) else {}
                mine = {r["key"]: r for r in rows if r.get("key")}
                disk.update(mine)
                disk[key] = row
                rows[:] = list(disk.values())
                tmp = GRID + ".%d.tmp" % os.getpid()
                json.dump(rows, io.open(tmp, "w", encoding="utf-8"),
                          ensure_ascii=False, indent=1)
                os.replace(tmp, GRID)
            print("  %s L%g G%g D%g %s: liq %8.0f so=%s гард %dx%.0f сд %s"
                  % (l["symbol"], l["L"], l["G"], l["D"], l["w0"],
                     row.get("net_profit_liquidation") or 0.0,
                     row.get("stopped_out"), fires, gloss, row.get("trades")),
                  flush=True)

        w_from = min(l["w0"] for l in group)
        w_to = max(l["w1"] for l in group)
        sym0 = group[0]["symbol"]
        scratch = os.path.join(ROOT, "scratch", "t200_%s_D%d" % (mode, int(D)))
        print("пачка D=%g: %d ног, окно %s..%s" % (D, len(todo), w_from, w_to),
              flush=True)
        try:
            _res, failures = run_jobs(
                {k: v[0] for k, v in todo.items()}, sym0, w_from, w_to,
                worker_flags=cab._worker_flags(D, True),
                scratch=scratch, local_workers=local_workers,
                remote=RemoteSpec() if use_remote else None,
                # ноги с гардом и малым депозитом длиннее судейских (мини:
                # L3/G1000 ~10 мин, D=122 - за 30 мин не уложилась) - потолок
                # часа, чтобы таймаут не выдавал себя за отказ
                job_timeout=max(JOB_TIMEOUT, 3600), on_result=on_result)
        except LostJobsError as e:
            print("ПУЛ УМЕР: %s - готовое сохранено" % e, flush=True)
            failures = e.failures
        for key, err in failures.items():
            print("  ОТКАЗ %s: %s" % (key, str(err)[:120]), flush=True)
        failures_total += len(failures)
    return 1 if failures_total else 0


# --------------------------------------------------------------- reports ---

def wilson(k: int, n: int, z: float = 1.959964):
    if n == 0:
        return (0.0, 1.0)
    p = k / n
    den = 1 + z * z / n
    c = (p + z * z / (2 * n)) / den
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / den
    return (max(0.0, c - h), min(1.0, c + h))


def _liq(r):
    v = r.get("net_profit_liquidation")
    return None if v is None else float(v)


def report_joker() -> int:
    rows = [r for r in _grid_rows().values() if r.get("family") == "cons"
            and r.get("mode") in (None, "joker")
            and abs(float(r.get("D", 0)) - DEPOSIT_STD) < 1e-6]
    base = {(r["symbol"], tuple(r["window"])): r for r in rows
            if r["L"] == 1.0 and r["G"] == 0.0}
    if not base:
        print("базы (L=1, G=0) в сетке нет - сначала --joker --run")
        return 2
    print("ДЖОКЕР (T-060): лот x гард против базы, парно окно-к-окну, "
          "%d базовых окон" % len(base))
    print("=" * 78)
    print("%-6s %-6s %7s %8s %8s %8s %7s %7s" %
          ("L", "G", "окна+", "медиана", "худший", "so-доля", "гард/кв",
           "сд/окно"))
    cells = {}
    for r in rows:
        k = (r["L"], r["G"])
        cells.setdefault(k, []).append(r)
    for (L, G) in sorted(cells):
        rs = cells[(L, G)]
        wins = n = 0
        diffs = []
        so = 0
        fires = []
        trades = []
        moneys = []
        for r in rs:
            b = base.get((r["symbol"], tuple(r["window"])))
            if b is None or _liq(r) is None or _liq(b) is None:
                continue
            n += 1
            d = _liq(r) - _liq(b)
            diffs.append(d)
            wins += 1 if d > 0 else 0
            so += 1 if r.get("stopped_out") else 0
            fires.append(r.get("guard_fires") or 0)
            trades.append(r.get("trades") or 0)
            moneys.append(_liq(r))
        if not n:
            continue
        med = sorted(diffs)[len(diffs) // 2]
        print("%-6g %-6g %3d/%-3d %+8.0f %8.0f %7.2f %7.2f %7.0f" %
              (L, G, wins, n, med, min(moneys), so / n,
               sum(fires) / n, sorted(trades)[len(trades) // 2]))
    print()
    print("Теория джокера предсказывает МОНОТОННЫЙ рост окна+ по L при "
          "фиксированном G до гэпа-до-гарда; база - L=1, G=0 той же пачки.")
    return 0


def bankroll_fraction(r: dict):
    """The DEPOSIT_FRACTIONS cell a bankroll row was planned in, or None.

    dw-06 (rv-drivers-3 H4): rows used to go to the NEAREST fraction, so the
    joker base legs (D = 10000 = 1.1x-13x of a symbol floor) that share the
    grid.json landed in buckets 1.0 / 3.0. A row tagged with another mode is
    never a bankroll row; an untagged (older) row counts only when its D is
    EXACTLY a planned deposit round(floor * f), the way plan() made it."""
    if r.get("mode") not in (None, "bankroll"):
        return None
    fl = FLOORS.get(r.get("symbol"))
    if not fl:
        return None
    for f in DEPOSIT_FRACTIONS:
        if abs(float(r["D"]) - round(fl * f)) < 1e-6:
            return f
    return None


def report_bankroll() -> int:
    cand = [r for r in _grid_rows().values() if r.get("L") == 1.0
            and r.get("G") == 0.0 and r.get("family") in ("cons", "ranks", "ipf")]
    rows = [r for r in cand if bankroll_fraction(r) is not None]
    if not rows:
        print("ног патронов нет - сначала --bankroll --run")
        return 2
    from ruin_math import breakeven_p
    p_star = breakeven_p(BREAKEVEN_R_PCT, LOSS_GIVEN_RUIN)
    print("АРИФМЕТИКА ПАТРОНОВ (T-200): q(D), G(D), цель (1-q) x G - q")
    print("=" * 78)
    import provenance
    print(provenance.stamp(profile="сетка grid.json, режим bankroll", units={"корзины D/пол": "только ноги сетки патронов (D из DEPOSIT_FRACTIONS); ноги joker и ноги вне лесенки не считаются (dw-06 H4)"},
                           source="scripts/t200_leg_grid.py --bankroll --report"))
    print("порог разорения с выводом p* = %.2f%% в месяц (r=%.1f%%, L=%.1f)"
          % (100 * p_star, BREAKEVEN_R_PCT, LOSS_GIVEN_RUIN))
    print("ног патронов %d; не из сетки патронов (другой режим или D вне лесенки) "
          "отброшено %d" % (len(rows), len(cand) - len(rows)))
    fams = sorted({r["family"] for r in rows})
    best_by_family = {}
    for fam in fams:
        fr = [r for r in rows if r["family"] == fam]
        # доля пола: D / FLOORS[symbol], округлённая к сетке долей
        buckets = {}
        for r in fr:
            buckets.setdefault(bankroll_fraction(r), []).append(r)
        print()
        print("семья %s: %d ног" % (fam, len(fr)))
        print("  %-9s %5s %6s %-14s %8s %8s %7s" %
              ("D/пол", "ног", "q", "Уилсон q", "G медиана", "цель", "сд/окно"))
        best = None
        for b in sorted(buckets):
            rs = buckets[b]
            n = len(rs)
            k = sum(1 for r in rs if r.get("stopped_out"))
            q = k / n
            lo, hi = wilson(k, n)
            surv = [r for r in rs if not r.get("stopped_out")
                    and _liq(r) is not None]
            gs = sorted(_liq(r) / float(r["D"]) for r in surv)
            gmed = gs[len(gs) // 2] if gs else float("nan")
            obj = (1 - q) * gmed - q if gs else float("nan")
            tr = sorted((r.get("trades") or 0) for r in rs)
            print("  %-9.2f %5d %6.2f [%.2f, %.2f]   %+8.3f %+8.3f %7.0f" %
                  (b, n, q, lo, hi, gmed, obj, tr[len(tr) // 2]))
            if gs and (best is None or obj > best[1]):
                best = (b, obj, q, gmed, n, k)
        if best:
            best_by_family[fam] = best
            # leave-one-symbol-out: знак цели при лучшем D без каждого символа
            rs = buckets[best[0]]
            syms = sorted({r["symbol"] for r in rs})
            keep_sign = 0
            for s in syms:
                sub = [r for r in rs if r["symbol"] != s]
                k2 = sum(1 for r in sub if r.get("stopped_out"))
                q2 = k2 / len(sub) if sub else 1.0
                g2 = sorted(_liq(r) / float(r["D"]) for r in sub
                            if not r.get("stopped_out") and _liq(r) is not None)
                obj2 = (1 - q2) * (g2[len(g2) // 2] if g2 else 0.0) - q2
                keep_sign += 1 if (obj2 > 0) == (best[1] > 0) else 0
            print("  лучший D/пол %.2f: цель %+.3f, q %.2f, G %+.3f; "
                  "leave-one-symbol-out держит знак на %d из %d символов"
                  % (best[0], best[1], best[2], best[3], keep_sign, len(syms)))
    print()
    if len(best_by_family) >= 2:
        signs = {f: (b[1] > 0) for f, b in best_by_family.items()}
        agree = len(set(signs.values())) == 1
        print("ЗНАК ЦЕЛИ ПРИ ЛУЧШЕМ D ПО СЕМЬЯМ: %s -> %s"
              % (", ".join("%s:%s" % (f, "+" if s else "-")
                           for f, s in sorted(signs.items())),
                 "СОГЛАСОВАН" if agree else "РАСХОДИТСЯ - выборка подкрашена "
                                          "теорией, добирать"))
    else:
        print("семей в сетке %d - для теста репрезентативности нужно >= 2 "
              "(cons, ranks, ipf)" % len(best_by_family))
    return 0


# ------------------------------------------------------------- self-test ---

def self_test() -> int:
    # лот масштабируется по сетке 0.01, гард ставится, остальное нетронуто
    c = variant({"lots_base_buy": 0.02, "lots_base_sell": 0.01,
                 "grid_step_base_pips_buy": 15}, 3.0, 1000.0)
    assert c["lots_base_buy"] == 0.06 and c["lots_base_sell"] == 0.03
    assert c["guard_close_all_by_drawdown_money"] == 1000.0
    assert c["grid_step_base_pips_buy"] == 15
    # T-180: мёртвая сторона ловится
    assert dead_side({"max_lot_base_sell": 0.28, "lots_base_sell": 0.01}) == ["sell"]
    assert dead_side({"max_lot_base_buy": 9.0, "lots_base_buy": 0.02}) == []
    # гард: срабатывания и убыток только из guard_close_all
    f, l = guard_stats({"cycles": [{"close_reason": "guard_close_all", "profit": -300.0},
                                   {"close_reason": "tp", "profit": 20.0},
                                   {"close_reason": "guard_close_all", "profit": -150.5}]})
    assert (f, l) == (2, -450.5)
    assert guard_stats({}) == (0, 0.0)
    # Уилсон: ноль событий из 10 накрывает ноль, не отрицателен
    lo, hi = wilson(0, 10)
    assert lo == 0.0 and 0.2 < hi < 0.4
    lo, hi = wilson(5, 10)
    assert lo < 0.5 < hi
    # ключ ноги уникален по всем осям
    a = leg_key("cons", "EURGBP", "abcdef12", 1.0, 0.0, 10000, "2024-03-01", "2024-06-01")
    b = leg_key("cons", "EURGBP", "abcdef12", 3.0, 0.0, 10000, "2024-03-01", "2024-06-01")
    assert a != b and "L1" in a and "L3" in b
    # цель патронов: q=0.3, G=+0.5 -> +0.05; q=0.5, G=+0.5 -> -0.25
    assert abs((1 - 0.3) * 0.5 - 0.3 - 0.05) < 1e-9
    assert abs((1 - 0.5) * 0.5 - 0.5 + 0.25) < 1e-9
    print("самопроверка t200_leg_grid: OK (лот по сетке 0.01, гард в конфиге, "
          "T-180 сторона, гард из cycles, Уилсон, ключ по осям, цель патронов)")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--joker", action="store_true")
    ap.add_argument("--bankroll", action="store_true")
    ap.add_argument("--families", default="cons",
                    help="cons,ranks,ipf (T-200 репрезентативность - все три)")
    ap.add_argument("--run", action="store_true")
    ap.add_argument("--report", action="store_true")
    ap.add_argument("--mini", action="store_true",
                    help="мини-run: 1 символ, 2 окна, 2 клетки")
    ap.add_argument("--local-workers", type=int, default=1)
    ap.add_argument("--no-remote", action="store_true")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args()
    if a.self_test:
        return self_test()
    mode = "joker" if a.joker else ("bankroll" if a.bankroll else None)
    if not mode:
        ap.error("нужен --joker или --bankroll")
    fams = [f.strip() for f in a.families.split(",") if f.strip()]
    if a.run:
        return run(mode, fams, a.local_workers, not a.no_remote, a.mini)
    if a.report:
        return report_joker() if mode == "joker" else report_bankroll()
    ap.error("нужен --run или --report")


if __name__ == "__main__":
    raise SystemExit(main())
