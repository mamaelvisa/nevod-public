# -*- coding: utf-8 -*-
"""Досчёт OOS для чемпионов АЛЬТЕРНАТИВНОГО правила ранжирования (Т12).

Зачем. scripts/rerank_probe.py отвечает бесплатно, но со смещением: фолд, где
новый чемпион НЕ попал в старый top-K, пропускается - его OOS никто не считал.
А это ровно те фолды, где правила расходятся СИЛЬНЕЕ всего, поэтому бесплатная
проба систематически занижает эффект. Здесь недостающие ноги считаются.

Дёшево: одна OOS-нога - это один прогон движка на трёхмесячном окне, минуты, а
не кампания. Их десятки, не тысячи.

ИСТОРИЧЕСКИЕ ПРОГОНЫ НЕ ТРОГАЕМ. Результаты пишутся в ОТДЕЛЬНЫЙ файл
<out_dir>/rerank_<rule>.json, а не дописываются в wf_state.json. Прогон,
на который ссылаются прошлые выводы, обязан остаться ровно таким, каким его
прочитали тогда.

  python -X utf8 scripts/rerank_fill.py --rank-by risk --dirs T3_USDCAD
  python -X utf8 scripts/rerank_fill.py --rank-by risk --limit 40
"""
from __future__ import annotations

import argparse
import glob
import importlib.util
import json
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
CATALOG = os.path.join(ROOT, "run_catalog")

_spec = importlib.util.spec_from_file_location(
    "wf_fill_mod", os.path.join(ROOT, "scripts", "walk_forward.py"))
wf = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(wf)


def _card_config(catalog_dir: str, run_id: str) -> tuple[dict, str] | None:
    """(config, symbol). Символ берётся из КАРТОЧКИ, а не из config -
    в config его нет, и первая версия этого инструмента из-за такой
    подмены пропустила все 34 ноги (громко, по одной строке на каждую,
    а не молча посчитала не тот символ)."""
    for p in glob.glob(os.path.join(catalog_dir, "**", f"*{run_id}*.json"), recursive=True):
        try:
            d = json.load(open(p, encoding="utf-8"))
        except Exception:                       # noqa: BLE001
            continue
        if d.get("run_id") == run_id:
            cfg, sym = d.get("config"), d.get("symbol")
            if cfg and sym:
                return cfg, sym
    return None


def missing(run_dir: str, rank_by: str) -> list[dict]:
    """Фолды, где чемпион нового правила остался без OOS."""
    state = os.path.join(run_dir, "wf_state.json")
    if not os.path.exists(state):
        return []
    try:
        raw = open(state, "rb").read()
        if not raw.strip(b"\x00 \t\r\n"):
            return []
        stt = json.loads(raw.decode("utf-8"))
    except Exception:                           # noqa: BLE001
        return []
    out = []
    for k, v in (stt.get("folds") or {}).items():
        cat = os.path.join(run_dir, k + "_IS")
        if not os.path.isdir(cat):
            continue
        have = {r["run_id"] for r in (v.get("oos_rows") or []) if r.get("error") is None}
        try:
            top = [r for r, _ in wf._top_runs(cat, 3, rank_by)]
        except Exception:                       # noqa: BLE001
            continue
        if not top or top[0] in have:
            continue
        got = _card_config(cat, top[0])
        if got is None:
            continue
        cfg, sym = got
        oos = v.get("oos") or []
        if len(oos) != 2:
            continue
        out.append({"fold": k, "run_id": top[0], "config": cfg, "symbol": sym,
                    "oos_from": oos[0], "oos_to": oos[1]})
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--rank-by", default="risk", choices=("recf", "net_liq", "risk"))
    ap.add_argument("--dirs", nargs="*", default=None)
    ap.add_argument("--limit", type=int, default=0, help="0 = без ограничения")
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()

    names = a.dirs or sorted(
        os.path.basename(os.path.dirname(p))
        for p in glob.glob(os.path.join(CATALOG, "*", "wf_state.json")))

    todo = []
    for n in names:
        run_dir = os.path.join(CATALOG, n)
        for job in missing(run_dir, a.rank_by):
            job["run"] = n
            todo.append(job)
    print(f"недостающих OOS-ног ({a.rank_by}): {len(todo)}")
    for j in todo[:12]:
        print(f"   {j['run']:<24} {j['fold']:<7} {j['run_id'][:8]}  "
              f"{j['oos_from']}..{j['oos_to']}")
    if len(todo) > 12:
        print(f"   ... и ещё {len(todo) - 12}")
    if a.dry_run or not todo:
        return 0
    if a.limit:
        todo = todo[:a.limit]

    # символ берём из первого сегмента имени карточки прогона - он же в
    # wf_state не хранится, а угадывать по имени каталога ненадёжно
    done: dict[str, dict] = {}
    t0 = time.time()
    for i, j in enumerate(todo, 1):
        run_dir = os.path.join(CATALOG, j["run"])
        cfg = j["config"]
        symbol = j.get("symbol")
        if not symbol:
            print(f"   [{i}/{len(todo)}] {j['run']}/{j['fold']}: в конфиге нет symbol - пропуск")
            continue
        # кортеж _oos_leg вырос дважды (кривые 08.08, депозит 09.08), а этот
        # вызыватель отстал ещё на первом шаге и молча падал бы распаковкой.
        # curves_path=None - перезаливка рангов кривых не пишет.
        job = (j["run_id"], cfg, symbol, j["oos_from"], j["oos_to"], True,
               None, 10000.0, j.get("direction", "both"))
        r = wf._oos_leg(job)
        done.setdefault(j["run"], {})[j["fold"]] = r
        el = time.time() - t0
        print(f"   [{i}/{len(todo)}] {j['run']}/{j['fold']} {j['run_id'][:8]}: "
              f"net_liq={r.get('oos_net_liq')} err={r.get('error')}  ({el:.0f}s)")

    for run, folds in done.items():
        # ОТДЕЛЬНЫЙ файл: исторический wf_state.json остаётся нетронутым
        p = os.path.join(CATALOG, run, f"rerank_{a.rank_by}.json")
        prev = {}
        if os.path.exists(p):
            try:
                prev = json.load(open(p, encoding="utf-8"))
            except Exception:                   # noqa: BLE001
                prev = {}
        prev.update(folds)
        tmp = f"{p}.{os.getpid()}.tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(prev, f, ensure_ascii=False, separators=(",", ":"))
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, p)
        print(f"записано: {os.path.relpath(p, ROOT)} ({len(folds)} фолдов)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
