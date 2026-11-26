# -*- coding: utf-8 -*-
"""T-114: лестница прибора против ЛОТОВ РЕАЛЬНОГО ПРОГОНА, а не против движка.

ЗАЧЕМ ИМЕННО ТРАССА. scripts/ladder_shape.py с 20.08 вызывает движок напрямую,
поэтому сверять его С ДВИЖКОМ бессмысленно - это тавтология, и ровно такую
круговую проверку я уже написал сегодня в другом месте и выбросил. Независимый
свидетель тут один: NEVOD_BASKET_TRACE, куда прогон пишет КАЖДЫЙ ордер каждой
закрытой корзины с его фактическим лотом.

ЧТО ПРОВЕРЯЕТСЯ: первое колено кривой прибора равно лоту ордера lvl=1 в трассе.
Берутся стороны с КАПОМ < 2 - там прибор и расходился: он применял кап уже к
первому колену, а движок отдаёт базу цикла до всякого капа
(tick_core.py:666-668).

ЧЕГО ПРОВЕРКА НЕ ДЕЛАЕТ, и это сказано, а не умолчано: сторона, не открывшая ни
одной корзины на окне, уликой НЕ является и считается отдельно. Молча зачесть её
как совпадение значило бы получить зелёный отчёт из пустоты.

    python -X utf8 scripts/t114_ladder_vs_engine.py --sides 20
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import re
import subprocess
import sys
import tempfile
from datetime import datetime

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

ORD_RE = re.compile(r"ORD lvl=(\d+) lot=([0-9.]+)")
# И CLOSE, И OPEN. Первая редакция ловила только OPEN - а его пишет лишь
# висяк на конце теста, тогда как КАЖДОЕ закрытие корзины пишется как
# CLOSE (tick_core.py:1566). На прогоне с 26 закрытиями по тейку парсер
# видел одну запись и отчитывался "корзин нет".
HEAD_RE = re.compile(r"^(?:CLOSE|OPEN) (BUY|SELL)", re.M)

CARD_DIRS = ["run_catalog/PARETO3_AUDUSD", "run_catalog/PARETO2_AUDUSD",
             "run_catalog/PARETO_AUDUSD_RECF_LIQ", "run_catalog/PARETO_SGB_GBPUSD",
             "run_catalog/T025_FX_VC0"]


def pick_sides(limit: int) -> list:
    """(путь, run_id, символ, сторона, кап) для сторон с капом < 2.

    КОНФИГ, КОТОРЫЙ ДВИЖОК ОТКАЗЫВАЕТСЯ СЧИТАТЬ, В ВЫБОРКУ НЕ БЕРЁТСЯ, и
    отсеянные считаются вслух. Первая редакция брала подряд и получала четыре
    "корзин нет" из четырёх: у карточек PARETO сплошь mult_stop 31-35 при
    пятнадцати коленах, и run_one_trial на них ПАДАЕТ. То же правило когда-то
    отсеяло 111 карточек из 112 у золота (FINDINGS). Спрашиваем ТОТ ЖЕ
    валидатор, которым отказывает раннер - cfg.validate(), - а не свою копию
    правила.
    """
    from python_bridge.config import SupervisorConfig
    out = []
    seen = set()
    skipped = 0
    for d in CARD_DIRS:
        for p in sorted(glob.glob(os.path.join(ROOT, d, "**", "*.json"), recursive=True)):
            base = os.path.basename(p)
            if base.startswith("_") or base == "manifest.json":
                continue
            try:
                with open(p, encoding="utf-8") as fh:
                    doc = json.load(fh)
            except (OSError, ValueError):
                continue
            cfg, sym = doc.get("config") or {}, doc.get("symbol")
            if not cfg or not sym:
                continue
            try:
                if SupervisorConfig(symbol=sym, **cfg).validate():
                    skipped += 1
                    continue
            except Exception:                                  # noqa: BLE001
                skipped += 1
                continue
            for side in ("buy", "sell"):
                cap = cfg.get(f"max_lot_base_{side}")
                rid = doc.get("run_id")
                if cap is None or cap >= 2 or (rid, side) in seen:
                    continue
                seen.add((rid, side))
                out.append({"path": p, "run_id": rid, "symbol": sym,
                            "side": side, "cap": float(cap), "cfg": cfg})
                if len(out) >= limit:
                    print(f"  (карточек отвергнуто валидатором движка: {skipped})",
                          flush=True)
                    return out
    print(f"  (карточек отвергнуто валидатором движка: {skipped})", flush=True)
    return out


def traced_first_lots(cfg: dict, symbol: str, a: str, b: str) -> dict:
    """{'buy'|'sell': лот ордера lvl=1} из трассы одного прогона."""
    fd, trace = tempfile.mkstemp(suffix=".txt", prefix="t114_")
    os.close(fd)
    os.unlink(trace)
    env = dict(os.environ, NEVOD_BASKET_TRACE=trace)
    code = (
        "import json,sys\n"
        "from datetime import datetime\n"
        "sys.path.insert(0, r'%s')\n"
        "from python_bridge.loadtest.supervisor_worker import run_one_trial\n"
        "cfg=json.loads(sys.stdin.read())\n"
        "cfg['vol_candle_max_size']=0\n"
        "run_one_trial(cfg, %r, datetime.fromisoformat(%r), datetime.fromisoformat(%r),\n"
        "  check_stop_out=True, truncate_at_stop_out=True, use_ledger_sweep=True,\n"
        "  enable_swap=True, enable_commission=True, delay_min_ms=0, delay_max_ms=0,\n"
        "  account_leverage=500, use_interleaved=False, reference_deposit=10000.0)\n"
        % (ROOT, symbol, a, b))
    # КОД ВОЗВРАТА ПРОВЕРЯЕТСЯ. Первая редакция его глотала, и четыре упавших
    # прогона отчитались как "корзин нет" - молчаливый отказ ровно того вида,
    # который этот проект ловит везде, кроме собственных новых скриптов.
    proc = subprocess.run([sys.executable, "-X", "utf8", "-c", code], cwd=ROOT,
                          env=env, input=json.dumps(cfg), text=True,
                          encoding="utf-8", capture_output=True, timeout=1800)
    if proc.returncode != 0:
        tail = (proc.stderr or "").strip().splitlines()[-1:] or ["без stderr"]
        raise RuntimeError(f"прогон упал (код {proc.returncode}): {tail[0]}")
    if not os.path.exists(trace):
        return {}
    with open(trace, encoding="utf-8", errors="replace") as fh:
        text = fh.read()
    os.unlink(trace)
    out = {}
    cur = None
    for line in text.splitlines():
        m = HEAD_RE.match(line)
        if m:
            cur = m.group(1).lower()
            continue
        m = ORD_RE.search(line)
        if m and cur and m.group(1) == "1" and cur not in out:
            out[cur] = float(m.group(2))
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--sides", type=int, default=20)
    ap.add_argument("--from", dest="a", default="2024-01-01")
    ap.add_argument("--to", dest="b", default="2024-04-01")
    args = ap.parse_args(argv)

    import ladder_shape as LS

    sides = pick_sides(args.sides)
    print(f"сторон с капом < 2 взято: {len(sides)}; окно {args.a}..{args.b}",
          flush=True)
    by_cfg = {}
    for s in sides:
        by_cfg.setdefault((s["run_id"], s["symbol"]), []).append(s)

    ok = miss = silent = 0
    print(f"  {'run_id':<10}{'сторона':<8}{'кап':>6}{'прибор':>9}{'трасса':>9}  вердикт",
          flush=True)
    for (rid, sym), group in by_cfg.items():
        traced = traced_first_lots(group[0]["cfg"], sym, args.a, args.b)
        for s in group:
            pred = float(LS.lot_curve(s["cfg"], sym, s["side"], 15)[0])
            got = traced.get(s["side"])
            if got is None:
                silent += 1
                verdict = "корзин нет - НЕ УЛИКА"
                shown = "-"
            elif abs(pred - got) < 1e-9:
                ok += 1
                verdict = "совпало"
                shown = f"{got:.2f}"
            else:
                miss += 1
                verdict = "РАСХОЖДЕНИЕ"
                shown = f"{got:.2f}"
            print(f"  {rid:<10}{s['side']:<8}{s['cap']:>6.2f}{pred:>9.2f}"
                  f"{shown:>9}  {verdict}", flush=True)
    print()
    print(f"совпало {ok}, расхождений {miss}, без улики {silent}")
    if miss:
        print("ОТКАЗ: прибор расходится с фактическим лотом прогона")
        return 1
    if ok < 20:
        print(f"НЕДОСТАТОЧНО УЛИК: критерий T-114 требует 20 сторон, есть {ok}")
        return 1
    print("КРИТЕРИЙ T-114 ВЫПОЛНЕН")
    return 0


if __name__ == "__main__":
    sys.exit(main())
