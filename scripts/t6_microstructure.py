# -*- coding: utf-8 -*-
"""Т6: сколько эджа переживает ухудшение микроструктуры?

Все выводы программы получены на «чистом» исполнении: реальный спред из
тиков, нулевая задержка. Реальность хуже — брокер расширяет спред в
неудобные моменты, ордера исполняются с лагом. Вопрос простой: если эдж
исчезает при умеренном ухудшении, то тонкая настройка геометрии не имеет
смысла, и приоритеты программы меняются целиком.

Три оси (флаги уже есть в движке, ничего изобретать не нужно):
  * spread_pad_pips - постоянная надбавка к спреду;
  * force_max_spread - «всегда максимальный спред» (жёсткий предел);
  * delay_min/max_ms - задержка исполнения.

ВАЖНО (guard-drop, обжигались трижды): при ненулевой задержке
interleaved-путь отключается и account guards НЕ применяются. Поэтому
задержка меряется ОТДЕЛЬНОЙ осью и её результат несопоставим с
guard-зависимыми конфигами напрямую - в отчёте это отмечается.

  python -X utf8 scripts/t6_microstructure.py            # dispatch
  python -X utf8 scripts/t6_microstructure.py --report
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

CATALOG = os.path.join(ROOT, "run_catalog", "T6_MICROSTRUCTURE")
LEGS = {"USDCAD": "docs/basket/final/USDCAD_final.json",
        "GBPUSD": "docs/basket/final/GBPUSD_final.json",
        "EURCAD": "docs/basket/final/EURCAD_final.json"}
DATE_FROM, DATE_TO = "2022-06-01", "2026-07-27"
DEPOSIT = 10_000

# ВАЖНО: надбавка к спреду и «всегда максимальный спред» - это ПОЛЯ
# КОНФИГА (spread_pad_pips / force_max_spread), а не флаги воркера
# (проверено 2026-08-05: --spread-pad-pips в CLI нет). Задержка же -
# наоборот, флаг. Поэтому варианты делятся на два вида.
# (имя, правки конфига, дополнительные флаги)
VARIANTS = [
    ("clean", {}, []),
    ("pad1", {"spread_pad_pips": 1.0}, []),
    ("pad3", {"spread_pad_pips": 3.0}, []),
    ("maxspread", {"force_max_spread": True}, []),
    ("delay200", {}, ["--delay-min-ms", "50", "--delay-max-ms", "200"]),
]


def base_flags() -> list:
    return ["--interleaved", "--check-stop-out", "--enable-swap",
            "--enable-commission", "--delay-min-ms", "0", "--delay-max-ms", "0",
            "--account-leverage", "500", "--stop-out-level-percent", "50",
            "--reference-deposit", str(DEPOSIT), "--grace-period-days", "21"]


def report() -> None:
    rows = []
    for p in glob.glob(os.path.join(CATALOG, "*.json")):
        d = json.load(open(p, encoding="utf-8"))
        m = (d.get("payload") or d).get("metrics") or d
        rows.append((d.get("key", os.path.basename(p)[:-5]),
                     m.get("net_profit_liquidation"), m.get("net_profit"),
                     m.get("trades")))
    if not rows:
        print("нет карточек")
        return
    print(f"{'конфиг':26} {'net_liq':>10} {'net':>10} {'сделок':>8}")
    base = {}
    for k, nl, n, t in sorted(rows):
        f = lambda v: format(v, ".0f") if isinstance(v, (int, float)) else "?"
        leg, var = k.rsplit("_", 1)
        if var == "clean" and isinstance(nl, (int, float)):
            base[leg] = nl
        loss = ""
        if var != "clean" and leg in base and isinstance(nl, (int, float)) and base[leg]:
            loss = f"  ({(nl / base[leg] - 1) * 100:+.0f}% от чистого)"
        print(f"{k:26} {f(nl):>10} {f(n):>10} {f(t):>8}{loss}")
    print("\nчитать: сколько процентов эджа съедает каждое ухудшение. Если "
          "умеренная надбавка к спреду уносит больше половины - тонкая "
          "настройка геометрии вторична по сравнению с качеством исполнения.")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--report", action="store_true")
    args = ap.parse_args()
    if args.report:
        report()
        return

    from python_bridge.study import dispatch_configs
    os.makedirs(CATALOG, exist_ok=True)
    # один вариант = одна кампания (флаги воркера общие для всех джобов),
    # поэтому гоняем последовательно по вариантам, ноги внутри - параллельно
    # ВАЖНО (2026-08-05): варианты СГРУППИРОВАНЫ по набору флагов, а не
    # гоняются по одному. Вариант это всего 3 джоба (3 ноги), и при 5
    # слотах (3 локальных + 2 фермы) их разбирали одни локальные, а ферма
    # простаивала. Все конфиг-варианты (надбавка спреда, max spread) имеют
    # ОДИНАКОВЫЕ флаги воркера, поэтому идут одной кампанией на 12 джобов;
    # задержка меняет флаги, поэтому остаётся отдельной.
    groups: dict = {}
    for var, cfg_over, extra in VARIANTS:
        groups.setdefault(tuple(extra), []).append((var, cfg_over))
    for extra, members in groups.items():
        cfgs = {}
        for var, cfg_over in members:
            for sym, path in LEGS.items():
                c = json.load(open(os.path.join(ROOT, path), encoding="utf-8"))
                c.update(cfg_over)
                c["__symbol__"] = sym
                c["__date_from__"] = DATE_FROM
                c["__date_to__"] = DATE_TO
                cfgs[f"{sym}_{var}"] = c
        var = "+".join(v for v, _ in members)
        extra = list(extra)
        flags = [f for f in base_flags()]
        if extra and "--delay-min-ms" in extra:   # заменяем нулевую задержку
            i = flags.index("--delay-min-ms")
            del flags[i:i + 4]
        flags += extra
        print(f"[T6] вариант {var}: {len(cfgs)} ног", flush=True)
        try:
            # 2 воркера (вернул 2026-08-05 после разбора): замер «8-12 ГБ»,
            # на котором я поднимал до 3, был снят в момент, когда ферму уже
            # душили 8 воскресших кампаний - доверия ему нет. Проверенное
            # значение: 2 x 15 ГБ из 46, с ним Т11 отработал 12/12 без сбоев.
            # ЛОКАЛЬНЫЕ СЛОТЫ ВКЛЮЧЕНЫ (2026-08-05): раньше стояло
            # local_reserve_gb=999 - запрет, потому что локальный воркер
            # мог тронуть IPC боевых ботов. Теперь диспетчер сам уводит
            # локальные слоты на кэш-only воркера, пока жив <MT5_LIVE_HOME>
            # (LIVE-SAFETY GATE, коммит 2cd87e1), так что запрет снят.
            # Бюджет: 72 ГБ свободно, 16 оставляем системе и ботам,
            # 15 ГБ на воркер => 3 локальных слота + 2 на ферме.
            dispatch_configs(f"t6_{var}", cfgs, "USDCAD", DATE_FROM, DATE_TO,
                             flags, CATALOG, local_reserve_gb=16.0,
                             local_per_worker_gb=15.0, local_cap=3,
                             mem_per_worker_mb=15000.0, remote_max_workers=2,
                             job_timeout=14400, allow_local_fallback=False)
        except Exception as e:      # noqa: BLE001 - один вариант не должен убить свип
            print(f"[T6] вариант {var} УПАЛ: {type(e).__name__}: {e}", flush=True)
    print("[T6] свип завершён", flush=True)


if __name__ == "__main__":
    main()
