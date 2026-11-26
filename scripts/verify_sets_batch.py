# -*- coding: utf-8 -*-
"""Конвейер сверки комьюнити-сетов (задача #32, 2026-07-09).

Поток: inventory -> py -> mt5, всё резюмируемо через леджер
run_catalog/community_sets/sets_ledger.json (одна запись на .set, ключ -
относительный путь; повторный запуск пропускает уже сделанное).

  python scripts/verify_sets_batch.py inventory   # конверсия всех сетов, символы, отказы
  python scripts/verify_sets_batch.py report      # сводка по леджеру
  python scripts/verify_sets_batch.py py [--symbols EURUSD,XAUUSD,...] [--limit N]
  python scripts/verify_sets_batch.py mt5 [--symbols ...] [--limit N] [--max-gap-info]
  python scripts/verify_sets_batch.py checkcards  # аудит целостности карточек (checksum)

Этап py: slow-интерливинг с полным нативом (как scripts/verify_set.py):
полный рецепт - swap+commission, delay 0/0, стоп-аут 50%, депозит 10000,
плечо 1:500, окно 2025-01-01..2025-06-01. Этап mt5: реальный проход через
tester_control с дословными входами сета, сравнение прибыли.

Классы символов:
- usd_profit (XXXUSD, XAUUSD): движок бит-честен, гэп читается строго;
- cross (профит не в USD): usd_per_unit_per_lot - статический снапшот
  tick_value/tick_size, MT5 пересчитывает конверсию постоянно -> гэп
  включает дрейф конверсии, порог мягче (помечается в леджере).
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from datetime import datetime

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SETS_DIR = os.path.join(ROOT, "sets")
LEDGER_DIR = os.path.join(ROOT, "run_catalog", "community_sets")
LEDGER = os.path.join(LEDGER_DIR, "sets_ledger.json")
# результаты py-этапа - по одному файлу на сет: параллельные шарды не
# гоняются за один леджер (read-modify-write всего файла); report/mt5
# вливают сайдкары в леджер
PY_RESULTS_DIR = os.path.join(LEDGER_DIR, "py_results")

# Двухбуквенные коды Qj-сетов («Резы_28_пар»): первая буква - база,
# вторая - котировка (A=AUD, C=CAD, E=EUR, F=CHF, G=GBP, J=JPY, N=NZD, U=USD)
_QJ_LETTER = {"A": "AUD", "C": "CAD", "E": "EUR", "F": "CHF", "G": "GBP",
              "J": "JPY", "N": "NZD", "U": "USD"}
_FULL_SYMBOLS = [
    "XAUUSD", "EURUSD", "GBPUSD", "USDJPY", "USDCHF", "USDCAD", "AUDUSD",
    "NZDUSD", "EURJPY", "EURGBP", "EURCHF", "EURCAD", "EURNZD", "EURAUD",
    "GBPJPY", "GBPCAD", "GBPCHF", "GBPAUD", "GBPNZD", "AUDCAD", "AUDNZD",
    "AUDJPY", "AUDCHF", "NZDCAD", "NZDCHF", "NZDJPY", "CADJPY", "CADCHF",
    "CHFJPY",
]


def infer_symbol(rel_path: str) -> str | None:
    up = rel_path.upper()
    if "XAU" in up:
        return "XAUUSD"
    for s in _FULL_SYMBOLS:
        if s in up:
            return s
    # Qj-код: отдельное слово из двух букв алфавита пар в ИМЕНИ файла
    name = os.path.basename(rel_path)
    for m in re.finditer(r"(?<![A-Za-z])([ACEFGJNU])([ACEFGJNU])(?![A-Za-z])", name):
        a, b = m.group(1), m.group(2)
        cand = _QJ_LETTER[a] + _QJ_LETTER[b]
        if cand in _FULL_SYMBOLS:
            return cand
    return None


def usd_profit(symbol: str) -> bool:
    return symbol.endswith("USD")


def load_ledger() -> dict:
    if os.path.exists(LEDGER):
        with open(LEDGER, encoding="utf-8") as f:
            return json.load(f)
    return {}


def save_ledger(ledger: dict) -> None:
    os.makedirs(LEDGER_DIR, exist_ok=True)
    tmp = LEDGER + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(ledger, f, ensure_ascii=False, indent=1)
    os.replace(tmp, LEDGER)


def _sidecar_path(rel: str, results_dir: str = PY_RESULTS_DIR) -> str:
    import hashlib
    return os.path.join(results_dir, hashlib.md5(rel.encode("utf-8")).hexdigest()[:16] + ".json")


def merge_py_sidecars(ledger: dict) -> int:
    """Вливает готовые сайдкары py-этапа в леджер (не трогая уже
    существующие py-записи). Возвращает число новых вливаний.
    Запечатанный сайдкар с несходящейся суммой в леджер НЕ вливается
    (порченые данные о деньгах хуже отсутствующих) - карточка остаётся
    на диске для разбора, пересчёт даст свежую. Легаси-карточки без
    checksum (волна до 10.07) вливаются как раньше."""
    from python_bridge import provenance

    if not os.path.isdir(PY_RESULTS_DIR):
        return 0
    merged = 0
    for rel, e in ledger.items():
        if "py" in e:
            continue
        p = _sidecar_path(rel)
        if os.path.exists(p):
            with open(p, encoding="utf-8") as f:
                doc = json.load(f)
            if provenance.CHECKSUM_FIELD in doc and not provenance.verify_card(doc):
                print(f"  !! ПОРЧЕНЫЙ САЙДКАР (checksum не сходится), пропущен: {p} ({rel})")
                continue
            e["py"] = doc["py"]
            if doc.get("piggy") is not None:
                e["piggy"] = doc["piggy"]
            if doc.get("provenance") is not None:
                e["py"]["provenance"] = doc["provenance"]
            merged += 1
    return merged


def cmd_checkcards() -> None:
    """Аудит целостности всех JSON-карточек результатов (py_results и
    py_results_fast): сумма сходится / карточка порчена / легаси без
    checksum. Ничего не меняет на диске."""
    from python_bridge import provenance

    for d in (PY_RESULTS_DIR, PY_RESULTS_DIR + "_fast"):
        if not os.path.isdir(d):
            continue
        ok = legacy = 0
        corrupt: list[str] = []
        for fn in sorted(os.listdir(d)):
            if not fn.endswith(".json"):
                continue
            path = os.path.join(d, fn)
            try:
                with open(path, encoding="utf-8") as f:
                    doc = json.load(f)
            except (json.JSONDecodeError, UnicodeDecodeError):
                corrupt.append(fn + " (не парсится)")
                continue
            if provenance.CHECKSUM_FIELD not in doc:
                legacy += 1
            elif provenance.verify_card(doc):
                ok += 1
            else:
                corrupt.append(fn + f" ({doc.get('rel', '?')})")
        print(f"{os.path.basename(d)}: целых {ok}, легаси (без checksum) {legacy}, "
              f"порченых {len(corrupt)}")
        for c in corrupt:
            print(f"  !! {c}")


def cmd_inventory() -> None:
    from python_bridge.set_converter import convert_file

    ledger = load_ledger()
    n_new = 0
    for dirpath, _dirs, files in os.walk(SETS_DIR):
        for fn in sorted(files):
            if not fn.lower().endswith(".set"):
                continue
            full = os.path.join(dirpath, fn)
            rel = os.path.relpath(full, SETS_DIR).replace("\\", "/")
            entry = ledger.setdefault(rel, {})
            entry["symbol"] = entry.get("symbol") or infer_symbol(rel)
            entry["symbol_class"] = (
                None if not entry["symbol"]
                else ("usd_profit" if usd_profit(entry["symbol"]) else "cross"))
            if "convert" in entry:
                continue  # уже инвентаризован
            n_new += 1
            try:
                conv = convert_file(full, strict=True)
                entry["convert"] = "ok"
                entry["version"] = getattr(conv, "version", None)
                entry["warnings"] = list(getattr(conv, "warnings", []) or [])
            except ValueError as e:
                # strict-отказ: собрать список неизвестных входов
                try:
                    conv = convert_file(full, strict=False)
                    entry["convert"] = "unknown_inputs"
                    entry["unknown"] = sorted(conv.unknown)
                except Exception as e2:  # noqa: BLE001
                    entry["convert"] = "error"
                    entry["error"] = repr(e2)[:300]
                _ = e
            except Exception as e:  # noqa: BLE001 - битый файл/кодировка
                entry["convert"] = "error"
                entry["error"] = repr(e)[:300]
    save_ledger(ledger)
    print(f"инвентаризация: {len(ledger)} сетов в леджере (+{n_new} новых)")
    cmd_report()


def cmd_report() -> None:
    ledger = load_ledger()
    if merge_py_sidecars(ledger):
        save_ledger(ledger)
    by_status: dict[str, int] = {}
    by_symbol: dict[str, int] = {}
    unknown_counts: dict[str, int] = {}
    for e in ledger.values():
        by_status[e.get("convert", "?")] = by_status.get(e.get("convert", "?"), 0) + 1
        sym = e.get("symbol") or "UNKNOWN"
        by_symbol[sym] = by_symbol.get(sym, 0) + 1
        for u in e.get("unknown", []):
            unknown_counts[u] = unknown_counts.get(u, 0) + 1
    print("-- конверсия --")
    for k, v in sorted(by_status.items()):
        print(f"  {k}: {v}")
    print("-- символы --")
    for k, v in sorted(by_symbol.items(), key=lambda kv: -kv[1]):
        print(f"  {k}: {v}")
    if unknown_counts:
        print("-- неизвестные входы (по числу сетов) --")
        for k, v in sorted(unknown_counts.items(), key=lambda kv: -kv[1]):
            print(f"  {k}: {v}")
    done_py = sum(1 for e in ledger.values() if "py" in e)
    done_mt5 = sum(1 for e in ledger.values() if "mt5" in e)
    print(f"-- прогресс -- py: {done_py}, mt5: {done_mt5}, всего: {len(ledger)}")
    gaps = [(rel, e) for rel, e in ledger.items()
            if "py" in e and "mt5" in e and e["py"].get("profit") is not None
            and e["mt5"].get("profit") is not None]
    if gaps:
        print("-- гэпы py<->MT5 --")
        for _rel, e in gaps:
            if e.get("gap_pct") is None:  # py дозрел позже mt5-этапа
                base = max(abs(e["mt5"]["profit"]), 1e-9)
                e["gap_pct"] = round((e["py"]["profit"] - e["mt5"]["profit"]) / base * 100.0, 2)
        save_ledger(ledger)
        for rel, e in sorted(gaps, key=lambda kv: -abs(kv[1].get("gap_pct") or 0)):
            pg = e.get("piggy") or {}
            extra = (f"  | копилка: +{pg['withdrawn']:.2f} выведено, актив {pg['active_balance_end']:.2f}"
                     + (f", SO {pg['stopped_out_at'][:10]}" if pg.get("stopped_out_at") else "")
                     ) if pg.get("withdrawn") is not None else ""
            print(f"  {e.get('gap_pct'):+7.2f}%  py {e['py']['profit']:+10.2f}  "
                  f"mt5 {e['mt5']['profit']:+10.2f}  [{e.get('symbol')}] {rel}{extra}")


def _runnable(ledger: dict, symbols: set[str] | None) -> list[tuple[str, dict]]:
    out = []
    for rel, e in sorted(ledger.items()):
        if e.get("convert") != "ok" or not e.get("symbol"):
            continue
        if symbols and e["symbol"] not in symbols:
            continue
        out.append((rel, e))
    return out


def cmd_py(symbols: set[str] | None, limit: int | None, date_from: str, date_to: str,
           shard: tuple[int, int] | None = None, fast: bool = False) -> None:
    import numpy as np

    from python_bridge import provenance, symbol_spec, tick_cache
    from python_bridge.engine.fills import ExecutionDelayModel
    from python_bridge.engine.tick_core import GateTimers, TickGridEngine, run_interleaved
    from python_bridge.engine.tick_core_fast import VectorizedTickGridEngine
    from python_bridge.engine.tick_core_fast_interleaved import run_interleaved_fast
    from python_bridge.set_converter import convert_file

    # fast-режим (#8): событийный интерливинг-драйвер; сайдкары пишутся в
    # ОТДЕЛЬНЫЙ каталог и в леджер НЕ вливаются - это A/B-дорожка против
    # slow-результатов волны (merge_py_sidecars читает только py_results)
    results_dir = PY_RESULTS_DIR + ("_fast" if fast else "")
    engine_cls = VectorizedTickGridEngine if fast else TickGridEngine
    runner = run_interleaved_fast if fast else run_interleaved

    # отпечаток кода/окружения - один на весь вызов (код за время шарда не
    # меняется); идёт в каждый сайдкар для разбора полётов
    fingerprint = provenance.engine_fingerprint(
        engine="fast-interleaved" if fast else "slow-interleaved")

    os.makedirs(results_dir, exist_ok=True)
    ledger = load_ledger()
    # нарезка шардов - ТОЛЬКО по стабильному списку (леджер), существование
    # сайдкара проверяется внутри цикла: ранние сайдкары параллельных шардов
    # сдвигали i::N-нарезку у стартовавших позже - пересечения и дыры
    # (волна fast A/B 10.07: 11 сетов выпали, eurusd_test посчитан дважды)
    todo = [(rel, e) for rel, e in _runnable(ledger, symbols) if fast or "py" not in e]
    if shard:
        i, n = shard
        todo = todo[i::n]
    todo = [(rel, e) for rel, e in todo
            if not os.path.exists(_sidecar_path(rel, results_dir))]
    if limit:
        todo = todo[:limit]
    print(f"py-этап{' FAST' if fast else ''}"
          f"{f' (шард {shard[0]}/{shard[1]})' if shard else ''}: {len(todo)} сетов")
    tick_windows: dict[str, object] = {}
    for i, (rel, e) in enumerate(todo, 1):
        sym = e["symbol"]
        print(f"[{i}/{len(todo)}] {sym} {rel}", flush=True)
        try:
            spec = symbol_spec.load(sym)
            pip = tick_cache.load_pip_size(sym)
            if sym not in tick_windows:
                tick_windows.clear()  # держим ОДНО окно тиков в памяти
                tick_windows[sym] = tick_cache.load_or_fetch(
                    sym, datetime.fromisoformat(date_from), datetime(2025, 8, 30))
            ticks = tick_windows[sym]
            ticks_w = ticks[ticks["time"] < date_to].reset_index(drop=True)
            conv = convert_file(os.path.join(SETS_DIR, rel))
            final = np.datetime64(date_to)
            conv.short_settings.final_stop_trading = final
            conv.long_settings.final_stop_trading = final

            # свечной фильтр: OHLC-бары фильтрового ТФ ресемплингом из
            # тиков, как в реальном тестере (блок из scripts/verify_set.py)
            first_order_bars = None
            if conv.short_settings.candles_for_open_first_order:
                import pandas as pd
                bar_time = ticks_w["time"].dt.floor(f"{conv.candle_filter_tf_minutes}min")
                agg = ticks_w.groupby(bar_time)["bid"].agg(["first", "max", "min", "last"])
                first_order_bars = pd.DataFrame({
                    "time": agg.index.values,
                    "open": agg["first"].to_numpy(),
                    "high": agg["max"].to_numpy(),
                    "low": agg["min"].to_numpy(),
                    "close": agg["last"].to_numpy(),
                })
            gates = GateTimers()

            def make(is_buy):
                s = conv.long_settings if is_buy else conv.short_settings
                if not (conv.trade_buy if is_buy else conv.trade_sell):
                    s.open_first_order = False
                    s.open_positions = False
                return engine_cls(
                    s, pip_size=pip, contract_size=spec.usd_per_unit_per_lot,
                    is_buy=is_buy,
                    delay_model=ExecutionDelayModel(min_ms=0, max_ms=0, seed=1),
                    account_leverage=500, swap_settings=spec.swap_settings(),
                    commission_settings=spec.commission_settings(),
                    shared_gates=gates, point_size=spec.point,
                    margin_hedged=spec.margin_hedged or None,
                    first_order_bars=first_order_bars,
                    collect_float_curve=False,
                )

            def one_run(sweep: bool) -> dict:
                se, le = make(False), make(True)
                t0 = datetime.now()
                sc, lc = runner(se, le, ticks_w, account_guards=conv.guards,
                                deposit=10000.0, stop_out_level_percent=50.0,
                                ledger_sweep=sweep)
                elapsed = (datetime.now() - t0).total_seconds()
                closed = [c for c in sc + lc if c.closed]
                open_snap = [c for c in sc + lc if not c.closed]
                out = {
                    "profit": round(sum(c.profit for c in closed)
                                    + sum(c.profit for c in open_snap), 2),
                    "closed_profit": round(sum(c.profit for c in closed), 2),
                    "cycles": len(closed),
                    "stopped_out_at": str(se.stopped_out_at) if se.stopped_out_at is not None else None,
                    "elapsed_sec": round(elapsed, 1),
                    "period": [date_from, date_to],
                    "at": datetime.now().isoformat(timespec="seconds"),
                }
                if sweep:
                    out["withdrawn"] = round(se.ledger_withdrawn, 2)
                    out["active_balance_end"] = round(se.ledger_active_balance, 2)
                return out

            # два прогона (решение пользователя 09.07): verify - честный гэп
            # с MT5 (в тестере копилки не существует); piggy - живая копилка
            # (балансовые лоты/маржин-гейт/стоп-аут видят активный баланс)
            res = one_run(sweep=False)
            piggy = one_run(sweep=True)
        except Exception as ex:  # noqa: BLE001 - конвейер не падает на одном сете
            res = {"profit": None, "error": repr(ex)[:500],
                   "at": datetime.now().isoformat(timespec="seconds")}
            piggy = None
            print(f"    ОШИБКА: {ex!r}", flush=True)
        # сайдкар вместо леджера: параллельные шарды не гоняются за файл;
        # запечатан checksum'ом (canonical-SHA256 без поля checksum)
        sp = _sidecar_path(rel, results_dir)
        card = provenance.seal({"rel": rel, "py": res, "piggy": piggy,
                                "provenance": fingerprint})
        with open(sp + ".tmp", "w", encoding="utf-8") as f:
            json.dump(card, f, ensure_ascii=False, indent=1)
        os.replace(sp + ".tmp", sp)
        if res.get("profit") is not None:
            so = res["stopped_out_at"]
            pg = (f" | копилка: выведено {piggy['withdrawn']:+.2f}, актив {piggy['active_balance_end']:.2f}"
                  + (f", SO {piggy['stopped_out_at']}" if piggy["stopped_out_at"] else "")) if piggy else ""
            print(f"    profit {res['profit']:+.2f}, cycles {res['cycles']}, "
                  f"{res['elapsed_sec']}s" + (f", СТОП-АУТ {so}" if so else "") + pg, flush=True)


def cmd_mt5(symbols: set[str] | None, limit: int | None, date_from: str, date_to: str) -> None:
    """Последовательные реальные MT5-проходы через scripts/verify_set.py
    --mt5-only (он шлёт команду tester_control и парсит результат)."""
    import subprocess

    ledger = load_ledger()
    merge_py_sidecars(ledger)
    # независим от py-этапа: гэп доклеивается, когда готовы обе стороны
    todo = [(rel, e) for rel, e in _runnable(ledger, symbols) if "mt5" not in e]
    if limit:
        todo = todo[:limit]
    print(f"mt5-этап: {len(todo)} сетов (последовательно)")
    for i, (rel, e) in enumerate(todo, 1):
        sym = e["symbol"]
        print(f"[{i}/{len(todo)}] {sym} {rel}", flush=True)
        cmd = [sys.executable, os.path.join(ROOT, "scripts", "verify_set.py"),
               os.path.join(SETS_DIR, rel), "--symbol", sym, "--mt5-only",
               "--date-from", date_from, "--date-to", date_to]
        try:
            r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8",
                               errors="replace", timeout=1800, cwd=ROOT)
            m = re.search(r"REAL MT5 : .*?'profit':\s*(-?[\d.]+)", r.stdout)
            if m:
                mt5_profit = float(m.group(1))
                e["mt5"] = {"profit": mt5_profit,
                            "at": datetime.now().isoformat(timespec="seconds")}
                py_profit = e.get("py", {}).get("profit")
                if py_profit is not None:
                    base = max(abs(mt5_profit), 1e-9)
                    e["gap_pct"] = round((py_profit - mt5_profit) / base * 100.0, 2)
                    print(f"    MT5 {mt5_profit:+.2f} | py {py_profit:+.2f} | гэп {e['gap_pct']:+.2f}%", flush=True)
                else:
                    print(f"    MT5 {mt5_profit:+.2f} (py ещё в очереди)", flush=True)
            else:
                e["mt5"] = {"profit": None,
                            "error": (r.stdout[-800:] + r.stderr[-400:]).strip(),
                            "at": datetime.now().isoformat(timespec="seconds")}
                print("    ОШИБКА: профит MT5 не распарсен (см. леджер)", flush=True)
        except subprocess.TimeoutExpired:
            e["mt5"] = {"profit": None, "error": "timeout 1800s",
                        "at": datetime.now().isoformat(timespec="seconds")}
            print("    ТАЙМАУТ 30 мин", flush=True)
        save_ledger(ledger)


def cmd_abfast() -> None:
    """A/B fast-интерливинга (#8): сравнивает fast-сайдкары (py py --fast)
    с py/piggy-записями леджера (slow-волна). Совпадение = равенство
    округлённых до цента profit/closed_profit/cycles/withdrawn и секунды
    стоп-аута - критерий строгой сверки."""
    ledger = load_ledger()
    fast_dir = PY_RESULTS_DIR + "_fast"
    rows = []
    n_ok = n_bad = n_missing = 0
    for rel, e in sorted(ledger.items()):
        if "py" not in e or e["py"].get("profit") is None:
            continue
        p = _sidecar_path(rel, fast_dir)
        if not os.path.exists(p):
            n_missing += 1
            continue
        with open(p, encoding="utf-8") as f:
            doc = json.load(f)
        fpy, fpg = doc["py"], doc.get("piggy")
        spy, spg = e["py"], e.get("piggy")
        problems = []
        if fpy.get("profit") is None:
            problems.append(f"fast error: {fpy.get('error')}")
        else:
            for k in ("profit", "closed_profit", "cycles", "stopped_out_at"):
                if spy.get(k) != fpy.get(k):
                    problems.append(f"py.{k}: slow={spy.get(k)} fast={fpy.get(k)}")
            if spg and fpg:
                for k in ("profit", "cycles", "withdrawn", "active_balance_end", "stopped_out_at"):
                    if spg.get(k) != fpg.get(k):
                        problems.append(f"piggy.{k}: slow={spg.get(k)} fast={fpg.get(k)}")
        speed = (f"{spy.get('elapsed_sec', 0):.0f}s -> {fpy.get('elapsed_sec', 0):.0f}s"
                 if fpy.get("profit") is not None else "-")
        if problems:
            n_bad += 1
            rows.append((rel, "РАСХОЖДЕНИЕ", speed, "; ".join(problems)))
        else:
            n_ok += 1
            rows.append((rel, "ok", speed, ""))
    for rel, verdict, speed, detail in rows:
        print(f"{verdict:>12}  {speed:>16}  {os.path.basename(rel)}"
              + (f"\n              {detail}" if detail else ""))
    print(f"\nИТОГ: совпало {n_ok}, разошлось {n_bad}, без fast-прогона {n_missing}")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("stage", choices=["inventory", "report", "py", "mt5", "abfast", "checkcards"])
    ap.add_argument("--symbols", default=None,
                    help="через запятую; default: все с конверсией ok")
    ap.add_argument("--limit", type=int, default=None)
    ap.add_argument("--date-from", default="2025-01-01")
    ap.add_argument("--date-to", default="2025-06-01")
    ap.add_argument("--shard", default=None,
                    help="py-этап: 'i/N' - обрабатывать каждый N-й сет начиная с i (параллельные шарды)")
    ap.add_argument("--fast", action="store_true",
                    help="py-этап: событийный fast-интерливинг (#8); сайдкары в py_results_fast, "
                         "в леджер не вливаются - сравнение стадией abfast")
    args = ap.parse_args()
    symbols = set(s.strip().upper() for s in args.symbols.split(",")) if args.symbols else None
    shard = None
    if args.shard:
        i, n = args.shard.split("/")
        shard = (int(i), int(n))
    if args.stage == "inventory":
        cmd_inventory()
    elif args.stage == "report":
        cmd_report()
    elif args.stage == "py":
        cmd_py(symbols, args.limit, args.date_from, args.date_to, shard=shard, fast=args.fast)
    elif args.stage == "abfast":
        cmd_abfast()
    elif args.stage == "checkcards":
        cmd_checkcards()
    else:
        cmd_mt5(symbols, args.limit, args.date_from, args.date_to)


if __name__ == "__main__":
    main()
