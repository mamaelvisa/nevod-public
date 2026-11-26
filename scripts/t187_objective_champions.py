#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""T-187: чемпионы V8/V9 по ИХ СОБСТВЕННЫМ целевым функциям - для сводного
суда трёх функций на одних окнах.

ЗАЧЕМ ОТДЕЛЬНЫЙ ВЫБОРЩИК. Судья t159_v2_judge выбирает чемпиона по
действующему критерию (доход/пол). Судить им каталог, набранный ПОД ДРУГУЮ
функцию, значит сравнивать не функции, а один критерий с самим собой: у
capped_income чемпион - максимум денег под потолком пола, у consistent_income
- лексикографика (доля прибыльных под-периодов, затем деньги). Каждому своё,
и балл считается ТЕМИ ЖЕ функциями из python_bridge.objective, что вели
кампанию - не переизобретением.

ДВА ОТСЕВА ДО ВЫБОРА, оба оплачены этой неделей:
  * вырожденная сторона (T-180): max_lot_base * lots_base нормализуется в
    ноль - сторона не торгует. V8/V9 набирались ДО влития починки розыгрыша
    (слита 01.09 01:25, кампании шли 30-31.08), поэтому их картотеки могут
    нести тот же клас.
  * карточка без метрик/с ошибкой - отсечки и жертвы голода памяти.

Метрики карточки лежат ПЛОСКО на test_run (не под ключом "metrics") - это
проверено на живой карточке, и выборщик читает обе формы.
"""
import argparse
import json
import io
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)
from python_bridge.catalog import cardfile  # noqa: E402  (T-231: cards may be .json.gz)


class _E:
    __slots__ = ("name", "path")

    def __init__(self, path):
        self.path = path
        self.name = os.path.basename(path)
sys.path.insert(0, ROOT)


def metrics_of(card: dict):
    """Плоские метрики прогона; None если прогона нет или он неудачный."""
    runs = card.get("test_runs")
    tr = runs[0] if isinstance(runs, list) and runs else None
    if not isinstance(tr, dict):
        return None
    if tr.get("error") or tr.get("pruned_reason"):
        return None
    m = tr.get("metrics")
    if isinstance(m, dict) and m:
        return m
    return tr if tr.get("trades") is not None else None


def degenerate(cfg: dict) -> bool:
    for s in ("buy", "sell"):
        ml, lo = cfg.get("max_lot_base_%s" % s), cfg.get("lots_base_%s" % s)
        if ml is None or lo is None:
            continue
        if round(float(ml) * float(lo) + 1e-12, 2) == 0.0:
            return True
    return False


def pick(catalog, objective_name: str):
    """(run_id, балл, денег, из скольких чистых) лучшей карточки.

    catalog - путь ЛИБО список путей: шарды одной кампании (T-195,
    суффиксы _S1.._SK) судятся ОДНИМ пулом, чемпион - по объединению.
    В ответе catalog_of_best - реальный каталог с карточкой победителя
    (бегуну судов нужен путь, где карточка лежит, а не имя семьи)."""
    from python_bridge import objective as obj
    fn = {"capped_income": obj.capped_income,
          "consistent_income": obj.consistent_income}[objective_name]
    dirs = [catalog] if isinstance(catalog, str) else list(catalog)
    scored = []
    n_clean = 0
    for d in dirs:
        for e in (_E(x) for x in cardfile.card_paths(d)):
            if e.name.startswith("_"):
                continue
            try:
                card = cardfile.read_json(e.path)
            except (OSError, ValueError):
                continue
            if not isinstance(card, dict):
                continue
            m = metrics_of(card)
            cfg = card.get("config") or {}
            if m is None or not cfg or degenerate(cfg):
                continue
            try:
                score = float(fn(m))
            except Exception:                                 # noqa: BLE001
                continue
            n_clean += 1
            liq = float(m.get("net_profit_liquidation") or 0.0)
            rid = card.get("run_id") or e.name[:-5]
            mm = m.get("seismo") or {}
            scored.append((score, rid, liq, d,
                           mm.get("max_month_share")
                           if isinstance(mm, dict) else None))
    if not scored:
        return None
    scored.sort(key=lambda t: -t[0])
    s, rid, liq, d, _mm = scored[0]
    return {"run_id": rid, "score": s, "liq": liq,
            "n_clean": n_clean, "catalog_of_best": d,
            # T-194: ранги 1..K тем же отсевом и той же функцией; ранг -
            # позиция по СОБСТВЕННОМУ баллу каталога, max_month_share едет
            # рядом для внутриячеечного контраста T-191(3)
            "top": [{"rank": i + 1, "run_id": r, "score": sc, "liq": lq,
                     "catalog_of_best": dd, "max_month_share": mmv}
                    for i, (sc, r, lq, dd, mmv) in enumerate(scored[:10])]}


def self_test() -> int:
    # вырожденность: та же арифметика, что в t180
    assert degenerate({"max_lot_base_buy": 0.28, "lots_base_buy": 0.01})
    assert not degenerate({"max_lot_base_buy": 5.7, "lots_base_buy": 0.02})
    # обе формы метрик читаются, отсечка и ошибка - нет
    assert metrics_of({"test_runs": [{"trades": 5, "net_profit": 1.0}]}) is not None
    assert metrics_of({"test_runs": [{"metrics": {"trades": 5}}]}) == {"trades": 5}
    assert metrics_of({"test_runs": [{"error": "x", "trades": 5}]}) is None
    assert metrics_of({"test_runs": [{"pruned_reason": "m", "trades": 5}]}) is None
    assert metrics_of({"test_runs": []}) is None
    # выбор максимизирует БАЛЛ функции, не деньги: карточка с меньшими
    # деньгами, но лучшим баллом обязана победить (иначе выборщик судит
    # чужим критерием - ровно то, от чего файл заведён)
    import tempfile, shutil
    d = tempfile.mkdtemp()
    try:
        def put(name, trades, liq, floor):
            # hour_epoch ОБЯЗАТЕЛЕН рядом с floating_min - joint_floating
            # отбрасывает ряд без часовой сетки (поймано самопроверкой:
            # первая редакция дала "hourly_curves без пригодных рядов")
            json.dump({"run_id": name, "config": {"lots_base_buy": 0.01,
                                                  "max_lot_base_buy": 5.0},
                       "test_runs": [{"trades": trades, "deposit": 10000.0,
                                      "net_profit_liquidation": liq,
                                      "hourly_curves": {"long": {
                                          "hour_epoch": [0, 1],
                                          "floating_min": [0.0, -floor]}}}]},
                      io.open(os.path.join(d, name + ".json"), "w",
                              encoding="utf-8"))
        put("small_floor", 10, 500.0, 100.0)     # мало денег, крошечный пол
        put("big_money", 10, 900.0, 2600.0)      # больше денег, пол выше капа
        r = pick(d, "capped_income")
        assert r and r["n_clean"] == 2, r
        assert r["run_id"] == "small_floor", (
            "capped_income обязан отвергнуть пол выше капа: %r" % r)
        # T-195: список каталогов = шарды одной семьи; чемпион по
        # объединению, catalog_of_best указывает на каталог с карточкой
        d2 = tempfile.mkdtemp()
        try:
            json.dump({"run_id": "shard_win", "config": {
                           "lots_base_buy": 0.01, "max_lot_base_buy": 5.0},
                       "test_runs": [{"trades": 10, "deposit": 10000.0,
                                      "net_profit_liquidation": 700.0,
                                      "hourly_curves": {"long": {
                                          "hour_epoch": [0, 1],
                                          "floating_min": [0.0, -50.0]}}}]},
                      io.open(os.path.join(d2, "shard_win.json"), "w",
                              encoding="utf-8"))
            ru = pick([d, d2], "capped_income")
            assert ru and ru["n_clean"] == 3, ru
            assert ru["run_id"] == "shard_win" and \
                ru["catalog_of_best"] == d2, (
                "чемпион шардовой семьи обязан браться по объединению: %r" % ru)
        finally:
            shutil.rmtree(d2, ignore_errors=True)
    finally:
        shutil.rmtree(d, ignore_errors=True)
    print("самопроверка t187_objective_champions: OK (свой балл, не деньги; "
          "вырожденные и битые отсеяны; обе формы метрик)")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", default="run_catalog/T187_CHAMPIONS/champions.json")
    ap.add_argument("--only", default="",
                    help="считать только семьи с этой подстрокой в имени - "
                         "точечный пересчёт вместо полного (полный обходит "
                         "все V8/V9 и стоит минуты)")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args()
    if a.self_test:
        return self_test()
    import glob
    import re
    rows = []
    # Шарды T-195 (суффикс _S<k>) собираются в СЕМЬЮ базового имени: одна
    # кампания, поделённая по сидам, судится одним пулом карточек - иначе
    # шардирование молча резало бы выбор до 1/K вселенной.
    found = []
    for pat in ("V8_*_CAP", "V8_*_CAP_S[0-9]*",
                "V9_*_CONS", "V9_*_CONS_S[0-9]*"):
        found += glob.glob(os.path.join(ROOT, "run_catalog", pat))
    fams = {}
    for c in sorted(set(found)):
        fam = re.sub(r"_S\d+$", "", os.path.basename(c))
        fams.setdefault(fam, []).append(c)
    print("%-22s %-18s %-10s %10s %10s %7s"
          % ("семья", "функция", "чемпион", "балл", "деньги", "чистых"))
    for fam in sorted(fams):
        if a.only and a.only not in fam:
            continue
        dirs = fams[fam]
        objname = ("capped_income" if fam.endswith("_CAP")
                   else "consistent_income")
        r = pick(dirs, objname)
        if not r:
            print("%-22s %-18s ПУСТО" % (fam, objname))
            continue
        cat_best = os.path.basename(r.pop("catalog_of_best"))
        rows.append({"catalog": cat_best, "family": fam,
                     "shards": len(dirs), "objective": objname, **r})
        mark = "" if len(dirs) == 1 else "  [шардов %d, карточка в %s]" % (
            len(dirs), cat_best)
        print("%-22s %-18s %-10s %10.2f %10.0f %7d%s"
              % (fam, objname, r["run_id"][:8], r["score"], r["liq"],
                 r["n_clean"], mark))
    out = os.path.join(ROOT, a.out)
    os.makedirs(os.path.dirname(out), exist_ok=True)
    json.dump(rows, io.open(out, "w", encoding="utf-8"), ensure_ascii=False,
              indent=1)
    print()
    print("записано:", a.out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
