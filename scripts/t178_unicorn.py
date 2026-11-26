#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""T-178: охота на «единорога» - конфиг с высокой доходностью на вложенный
доллар, который при подъёме лота до линии риска обойдёт крупных середняков.

ОТКУДА ВОПРОС (оператор, 30.08). В тестере MT5 попадаются сеты со скромной
абсолютной прибылью, но отличными КАЧЕСТВЕННЫМИ числами: маленькая просадка,
много сделок, высокая доходность на доллар капитала. Простое увеличение лота
уложило бы ими на лопатки победителей по абсолютной прибыли - ЕСЛИ
масштабирование линейно.

ЧТО ЗДЕСЬ ПРОВЕРЯЕТСЯ, И ЭТОГО НИКТО НЕ ДЕЛАЛ. Доход на пол инвариантен к
масштабу ТОЛЬКО при линейности: и прибыль, и пол обязаны множиться на тот же
коэффициент. Против этого есть измеренная мина - кап лота (max_lot) у нас
КОЭФФИЦИЕНТ к базовому лоту, а не абсолют (engine/settings.py:141), поэтому
форма лестницы при подъёме сохраняется сама; но есть и шаг объёма 0.01, и
маржа (на плече 1:40 особенно), и проскальзывание, которое с объёмом растёт
нелинейно. Поэтому прибор не УМНОЖАЕТ числа на бумаге, а ПРОГОНЯЕТ поднятый
конфиг и сверяет с предсказанием.

РАЗЛИЧИТЕЛЬ, без которого охота бессмысленна. Маленький пол получается двумя
разными способами, дающими одинаковое отношение при противоположном будущем:

    ЭФФЕКТИВНОСТЬ - конфиг зарабатывает тем же капиталом больше: оборот
        живой, висяков нет, рычаги выходов не задействованы;
    АМПУТАЦИЯ - конфиг просто отказывается держать риск: режет корзины рано,
        пол падает, доход падает сильнее, а отношение в пределах ОДНОГО окна
        всё ещё выглядит хорошо.

30.08 это измерено на живом примере: чемпион по отношению нагрузился семьёй
выходов, удвоил балл на отборе (доход/пол 4.86 -> 8.74) и проиграл ВСЕ десять
окон вне выборки. Поэтому колонки различителя печатаются рядом с отношением,
а не прячутся.

ЧЕГО ПРИБОР НЕ ЛЕЧИТ, и это надо знать заранее: хвост масштабируется вместе
со всем остальным. Промах безубытка (T-167: в 1.58 раза даже при НУЛЕВЫХ
издержках) инвариантен к лоту ровно так же, как отношение - единорог,
поднятый в десять раз, несёт и завал в десять раз.

    python -X utf8 scripts/t178_unicorn.py --plan CATALOG
    python -X utf8 scripts/t178_unicorn.py --verify CATALOG --top 3
    python -X utf8 scripts/t178_unicorn.py --self-test
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import threading
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

OUT_ROOT = os.path.join(ROOT, "run_catalog", "T178_UNICORN")
DEPOSIT = 10000.0
#: доля депозита, до которой поднимаем пол - та же линия, что у capped_income
RISK_LINE_SHARE = 0.25
#: шаг объёма брокера: подъём лота квантуется, и это первая причина
#: нелинейности, которую прибор обязан УВИДЕТЬ, а не предположить
VOLUME_STEP = 0.01
JOB_TIMEOUT = 1800
#: допустимый промах предсказания, выше которого масштаб объявляется нелинейным
LINEARITY_TOL = 0.10


def floor_of(tr: dict):
    """|сумма минимумов плавающей по сторонам| - конвенция payload_row."""
    hc = tr.get("hourly_curves") or {}
    worst = None
    for key in ("long", "short"):
        fm = [x for x in ((hc.get(key) or {}).get("floating_min") or [])
              if x is not None]
        if fm:
            worst = (worst or 0.0) + min(fm)
    return abs(worst) if worst is not None else None


def _cards(catalog: str):
    for e in os.scandir(catalog):
        if e.is_file() and e.name.endswith(".json") and not e.name.startswith("_"):
            yield e


def scale_factor(floor: float, deposit: float = DEPOSIT,
                 share: float = RISK_LINE_SHARE) -> float:
    """Во сколько раз поднять лот, чтобы пол дошёл до линии риска."""
    if not floor or floor <= 0:
        return 0.0
    return (share * deposit) / floor


def quantize_lot(lot: float, step: float = VOLUME_STEP) -> float:
    """Лот брокера дискретен. Округление ВНИЗ: подняться выше линии риска
    хуже, чем недобрать - линия и есть смысл упражнения."""
    if lot <= 0:
        return 0.0
    return max(step, round(int(round(lot / step, 6)) * step, 2))


def scaled_config(cfg: dict, k: float) -> dict:
    """Конфиг с лотом, поднятым в k раз.

    Масштабируется ТОЛЬКО базовый лот обеих сторон. max_lot трогать не надо:
    он КОЭФФИЦИЕНТ к базовому лоту, поэтому едет следом сам и форма лестницы
    сохраняется. Геометрия в пипсах от лота не зависит вовсе."""
    out = dict(cfg)
    for side in ("buy", "sell"):
        f = "lots_base_" + side
        if out.get(f):
            out[f] = quantize_lot(float(out[f]) * k)
    return out


def unicorn_rows(catalog: str) -> list:
    """Строки-кандидаты с отношением И колонками различителя."""
    rows = []
    for e in _cards(catalog):
        try:
            doc = json.load(open(e.path, encoding="utf-8"))
        except (OSError, ValueError):
            continue
        tr = (doc.get("test_runs") or [{}])[0]
        m = tr.get("metrics") or tr
        cfg = doc.get("config") or {}
        liq = m.get("net_profit_liquidation")
        floor = floor_of(tr)
        if liq is None or not floor or not cfg:
            continue
        cycles = tr.get("cycles") or []
        hangs = sum(1 for c in cycles if not c.get("closed"))
        exits_on = sum(1 for f in (
            "close_basket_at_floating_money_base_buy",
            "close_basket_at_floating_money_base_sell",
            "close_basket_at_level_base_buy",
            "close_basket_at_level_base_sell") if cfg.get(f))
        rows.append({
            "run_id": doc.get("run_id") or e.name,
            "ipf": float(liq) / floor,
            "net_liq": float(liq),
            "floor": floor,
            "trades": m.get("trades"),
            "hangs": hangs,
            "exits_on": exits_on,
            "lot_buy": cfg.get("lots_base_buy"),
            "k": scale_factor(floor),
            "cfg": cfg,
        })
    return rows


def verdict_kind(r: dict) -> str:
    """ЭФФЕКТИВНОСТЬ или АМПУТАЦИЯ - различитель, ради которого всё."""
    if r.get("exits_on"):
        return "АМПУТАЦИЯ?"
    if (r.get("trades") or 0) > 0:
        return "эффективность"
    return "неясно"


def plan(catalog: str, top: int) -> int:
    rows = sorted(unicorn_rows(catalog), key=lambda r: -r["ipf"])  # rank:ok - верхушка каталога это СПИСОК НА ОСМОТР человеком, а не отобранный конфиг
    if not rows:
        print("ОТКАЗ: в " + catalog + " нет карточек с кривыми и деньгами")
        return 1
    print("каталог %s: карточек с полом %d, линия риска %.0f%% от %s"
          % (catalog, len(rows), RISK_LINE_SHARE * 100, format(DEPOSIT, ",.0f")))
    print()
    print("  run_id      доход/пол   деньги $    пол $   лот   ПОДЪЁМ        "
          "сделок висяк выходы  что это")
    for r in rows[:top]:
        k = r["k"]
        lot_new = quantize_lot((r["lot_buy"] or 0.01) * k)
        print("  %-10s %9.3f %10s %8s %5.2f x%6.1f -> %-5.2f %6s %5d %6d  %s"
              % (r["run_id"][:8], r["ipf"], format(r["net_liq"], ",.0f"),
                 format(r["floor"], ",.0f"), (r["lot_buy"] or 0.0), k, lot_new,
                 str(r["trades"]), r["hangs"], r["exits_on"], verdict_kind(r)))
    print()
    print("ПРЕДСКАЗАНИЕ ЛИНЕЙНОСТИ: поднятый конфиг обязан дать деньги и пол,")
    print("умноженные на ТОТ ЖЕ коэффициент. Промах больше %.0f%% - и отношение"
          % (LINEARITY_TOL * 100))
    print("НЕ инвариантно к масштабу, а значит доходность на вложенный доллар")
    print("нельзя переносить между лотами, и вся охота держится на неверной")
    print("посылке.")
    return 0


def verify(catalog: str, top: int, local_workers: int) -> int:
    """Прогоняет поднятые конфиги на ТОМ ЖЕ окне и сверяет с предсказанием."""
    import config_ab as cab
    from python_bridge.dispatch import LostJobsError, run_jobs
    from leg_key import leg_key
    rows = sorted(unicorn_rows(catalog), key=lambda r: -r["ipf"])[:top] # rank:ok - то же: короткий список для осмотра, вердикта по нему не выносится
    if not rows:
        print("ОТКАЗ: нечего проверять")
        return 1
    symbol = win = None
    for e in _cards(catalog):
        doc = json.load(open(e.path, encoding="utf-8"))
        symbol = symbol or doc.get("symbol")
        tr = (doc.get("test_runs") or [{}])[0]
        if tr.get("period"):
            win = tuple(tr["period"])
        if symbol and win:
            break
    if not symbol or not win:
        print("ОТКАЗ: не нашёл символ и окно каталога")
        return 1
    # T-181, ВОРОТА ПРОИСХОЖДЕНИЯ - именно этот прибор на них обжёгся:
    # 30.08 сравнение карточки (движок 94c7e527, невоспроизводимая выкладка)
    # со свежим прогоном родило вывод «пол растёт вдвое быстрее лота»,
    # проживший сутки. Правило: сравнивать карточку со свежим прогоном можно
    # только при РАВЕНСТВЕ выкладок; неравенство - отказ с числами, обход -
    # только явным --force (его тут намеренно НЕТ: единорог без чистой базы
    # не измерим вообще, форсить нечего).
    try:
        from provenance_gate import card_core_hash, refuse_reason, load_index
        from python_bridge import provenance as _prov
        fresh = _prov.core_sha256()[:8]
        sample = next(_cards(catalog), None)
        card_hash = None
        if sample is not None:
            card_hash = card_core_hash(
                json.load(open(sample.path, encoding="utf-8")))
        why = refuse_reason(card_hash, fresh, load_index())
        if why:
            print("ОТКАЗ ВОРОТ ПРОИСХОЖДЕНИЯ (T-181): " + why)
            return 1
    except ImportError as e:
        print("ворота происхождения недоступны (%s) - продолжаю БЕЗ них, "
              "и это сказано вслух" % e)
    os.makedirs(OUT_ROOT, exist_ok=True)
    state = os.path.join(OUT_ROOT, symbol + "_scaled.json")
    out = json.load(open(state, encoding="utf-8")) \
        if os.path.exists(state) else []
    done = {r.get("key") for r in out if not r.get("error")}

    todo = {}
    for r in rows:
        cfg2 = scaled_config(r["cfg"], r["k"])
        key = leg_key("SCALED", cfg2, symbol, win[0], win[1])
        if key in done:
            continue
        job = dict(cfg2)
        job["__date_from__"], job["__date_to__"] = win
        todo[key] = (job, r)
    print("поднятых конфигов к счёту %d из %d, переиспользовано %d, окно %s..%s"
          % (len(todo), len(rows), len(rows) - len(todo), win[0], win[1]))
    if todo:
        lock = threading.Lock()

        def on_result(key, payload):
            _job, r = todo[key]
            row = cab.payload_row("scaled", win[0], win[1], payload, [],
                                  time.time())
            row.update({"key": key, "run_id": r["run_id"], "k": r["k"],
                        "base_net": r["net_liq"], "base_floor": r["floor"],
                        "symbol": symbol})
            with lock:
                out[:] = [x for x in out if x.get("key") != key] + [row]
                json.dump(out, open(state, "w", encoding="utf-8"),
                          ensure_ascii=False)
            print("  %s x%.1f: net_liq %s"
                  % (r["run_id"][:8], r["k"],
                     format(row.get("net_profit_liquidation") or 0, ",.0f")),
                  flush=True)

        try:
            run_jobs({k: v[0] for k, v in todo.items()}, symbol, win[0], win[1],
                     worker_flags=cab._worker_flags(DEPOSIT, True),
                     scratch=os.path.join(ROOT, "scratch", "t178"),
                     local_workers=local_workers, remote=None,
                     job_timeout=JOB_TIMEOUT, on_result=on_result)
        except LostJobsError as e:
            print("  ПУЛ УМЕР: %s - готовое сохранено" % e)
    return _report(out, rows)


def _report(out: list, rows: list) -> int:
    by_id = {r["run_id"]: r for r in rows}
    print()
    print("СВЕРКА С ПРЕДСКАЗАНИЕМ ЛИНЕЙНОСТИ:")
    print("  run_id      подъём  деньги ждали  получили  промах   "
          "пол ждали  получили  промах   вердикт")
    ok = bad = 0
    for row in out:
        r = by_id.get(row.get("run_id"))
        if not r:
            continue
        k = row.get("k") or 1.0
        want_net = r["net_liq"] * k
        got_net = row.get("net_profit_liquidation")
        want_fl = r["floor"] * k
        got_fl = abs(row.get("worst_floating") or 0.0) or None
        if got_net is None:
            continue
        miss_n = (got_net - want_net) / abs(want_net) if want_net else 0.0
        miss_f = ((got_fl - want_fl) / want_fl) if (got_fl and want_fl) else 0.0
        flag = "OK" if abs(miss_n) <= LINEARITY_TOL else "НЕЛИНЕЙНО"
        ok += flag == "OK"
        bad += flag != "OK"
        print("  %-10s x%6.1f %13s %9s %+7.1f%% %11s %9s %+7.1f%%  %s"
              % (row["run_id"][:8], k, format(want_net, ",.0f"),
                 format(got_net, ",.0f"), miss_n * 100,
                 format(want_fl, ",.0f"), format(got_fl or 0, ",.0f"),
                 miss_f * 100, flag))
    print()
    print("ЛИНЕЙНО: %d, НЕЛИНЕЙНО: %d. Отношение инвариантно к масштабу только"
          % (ok, bad))
    print("пока промах мал - иначе доходность на вложенный доллар НЕЛЬЗЯ")
    print("переносить между лотами.")
    return 0


def self_test() -> int:
    assert abs(scale_factor(250.0) - 10.0) < 1e-9, scale_factor(250.0)
    assert scale_factor(2500.0) == 1.0
    assert scale_factor(0.0) == 0.0                 # пола нет - подъёма нет

    assert quantize_lot(0.232) == 0.23
    assert quantize_lot(0.239) == 0.23
    assert quantize_lot(0.0001) == 0.01             # никогда ниже шага

    cfg = {"lots_base_buy": 0.02, "lots_base_sell": 0.01,
           "max_lot_base_buy": 8.0, "grid_step_base_pips_buy": 23}
    s = scaled_config(cfg, 10.0)
    assert s["lots_base_buy"] == 0.2 and s["lots_base_sell"] == 0.1
    assert s["max_lot_base_buy"] == 8.0, "кап - коэффициент, его не трогаем"
    assert s["grid_step_base_pips_buy"] == 23, "геометрия от лота не зависит"
    assert cfg["lots_base_buy"] == 0.02, "исходный конфиг не портим"

    # различитель: те же деньги и тот же пол, разная природа
    assert verdict_kind({"exits_on": 0, "hangs": 0, "trades": 120}) \
        == "эффективность"
    assert verdict_kind({"exits_on": 2, "hangs": 0, "trades": 300}) \
        == "АМПУТАЦИЯ?"
    assert verdict_kind({"exits_on": 0, "hangs": 0, "trades": 0}) == "неясно"
    print("самопроверка t178_unicorn: OK (подъём до линии, квантование вниз, "
          "масштабируется только лот, различитель эффективность/ампутация)")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--plan", metavar="CATALOG")
    ap.add_argument("--verify", metavar="CATALOG")
    ap.add_argument("--top", type=int, default=5)
    ap.add_argument("--local-workers", type=int, default=2)
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args()
    if a.self_test:
        return self_test()
    if a.plan:
        return plan(a.plan, a.top)
    if a.verify:
        return verify(a.verify, a.top, a.local_workers)
    ap.print_help()
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
