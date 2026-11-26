# -*- coding: utf-8 -*-
"""T-462: почасовые кривые для паспортных пулов восьми ног - закрыть вопрос T-411.

ЗАЧЕМ. Оператор 25.09: "Остальные 9 ног проверить нечем, кривых нет. - Делаем кривые,
запускай прогоны". Меняет ли копилка чемпиона ноги (T-411), можно проверить только по
почасовым кривым и циклам, а паспортные карточки кампаний T-215 хранят одни итоги. У 13
ног из 22 ответ уже есть (T-411, T-460); CADJPY запрещена к кампаниям, её чемпион
вопроса не имеет. Остаются 8 ног - 237 паспортных конфигов.

ЧТО ПРОГОНЯЕТСЯ. Ровно то, из чего кампания выбирала чемпиона: конфиги, прошедшие
паспортные ворота (сертификат есть И пройден - T-461 п.3: обновление реестра проверяет
только наличие), с ТЕМ ЖЕ набором флагов, что записан в самих паспортных карточках
(один набор у всех 237: путь по сторонам, депозит 90 000, стоп-аут после прогона). Не
флаги T-214 (--interleaved --use-ledger-sweep): другой путь - другой мир, и сверка с
карточкой до единицы тогда ничего бы не доказывала.

СУД НАД ПРОГОНОМ. Тестер торгует без пола, движок детерминирован (T-461, подтверждено
25.09), значит перепрогон обязан повторить доход, пол и сделки паспортной карточки ДО
ЕДИНИЦЫ, а в карточке результата обязаны быть почасовые кривые и циклы. Это число,
которое может появиться только на верном пути; --verify печатает его по каждому конфигу.

    python -X utf8 scripts/t462_passport_curves.py --plan
    python -X utf8 scripts/t462_passport_curves.py --mini          # EURUSD, два конфига
    python -X utf8 scripts/t462_passport_curves.py --verify
    python -X utf8 scripts/t462_passport_curves.py --run           # все 237
    python -X utf8 scripts/t462_passport_curves.py --self-test
"""
import argparse
import io
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

NL = chr(10)
STUDY = "t462_passport_curves"
LEGS = ("AUDCHF", "AUDJPY", "AUDNZD", "EURNZD", "EURUSD", "GBPCAD", "GBPNZD", "NZDJPY")
DATE_FROM, DATE_TO = "2022-06-01", "2026-07-15"
CATALOG = os.path.join(ROOT, "run_catalog", "T462_PASSPORT_CURVES")
MANIFEST = os.path.join(CATALOG, "t462_manifest.json")
LOCK = os.path.join(ROOT, "logs", "t462_passport_curves.lock")
REGISTRY = os.path.join(ROOT, "run_catalog", "T215_CHAMPIONS", "champions.json")
#: сверка "до единицы": доход и пол - в пределах цента, сделки - точно
TOL = 0.01


def passed_cards(catalog: str) -> list:
    """(путь, карточка) каждого конфига каталога с ПРОЙДЕННЫМ сертификатом."""
    from python_bridge.catalog import cardfile
    import champion_judge as cj
    out = []
    for p in cardfile.card_paths(os.path.join(ROOT, "run_catalog", catalog)):
        b = os.path.basename(p)
        if b.endswith(".cert.json") or b in ("arms.json", "manifest.json"):
            continue
        cp = cj.cert_path(p)
        if not os.path.exists(cp):
            continue
        try:
            if not json.load(io.open(cp, encoding="utf-8")).get("passed", False):
                continue
            out.append((p, cardfile.read_json(p)))
        except (OSError, ValueError):
            continue
    return out


def recorded(card: dict) -> dict:
    """Итоги паспортной карточки, с которыми обязан сойтись перепрогон."""
    tr = (card.get("test_runs") or [{}])[0] or {}
    m = tr.get("metrics") or tr
    return {"income": m.get("net_profit_liquidation"), "floor": m.get("equity_max_drawdown"),
            "trades": m.get("trades"), "flags": list(tr.get("worker_flags") or []),
            "period": list(tr.get("period") or [])}


def build_jobs(legs=LEGS, limit: int = 0) -> tuple:
    """({ключ: (символ, конфиг)}, манифест, набор флагов). Флаги берутся из карточек и
    обязаны быть ОДНИМ набором - иначе одна подача смешала бы миры."""
    reg = json.load(io.open(REGISTRY, encoding="utf-8"))
    jobs, manifest, flagsets = {}, {}, set()
    for e in reg:
        sym = e.get("symbol")
        if sym not in legs:
            continue
        champ = str(e.get("run_id") or "")[:8]
        rows = passed_cards(e["catalog"])
        # чемпион первым: мини-прогон обязан его содержать, иначе сверять не с чем
        rows.sort(key=lambda pc: (str(pc[1].get("run_id") or "")[:8] != champ,
                                  os.path.basename(pc[0])))
        if limit:
            rows = rows[:limit]
        for p, card in rows:
            rid = str(card.get("run_id") or os.path.basename(p).split(".")[0][-8:])[:8]
            cfg = {k: v for k, v in (card.get("config") or {}).items() if k != "symbol"}
            if not cfg:
                continue
            rec = recorded(card)
            flagsets.add(tuple(rec["flags"]))
            key = "%s__%s" % (sym, rid)
            jobs[key] = (sym, cfg)
            manifest[key] = {"symbol": sym, "run_id": rid, "is_champion": rid == champ,
                             "catalog": e["catalog"], "source": os.path.relpath(p, ROOT),
                             "recorded": {k: rec[k] for k in ("income", "floor", "trades",
                                                              "period")}}
    if len(flagsets) != 1:
        raise SystemExit("[t462] наборов флагов %d, а должен быть один - подача смешала "
                         "бы миры: %s" % (len(flagsets), sorted(flagsets)[:3]))
    return jobs, manifest, list(next(iter(flagsets)))


def run(legs=LEGS, limit: int = 0, slots: int = 14) -> int:
    from python_bridge.study import dispatch_multi_symbol, study_exit
    from python_bridge.fleet_policy import mem_per_worker_for
    jobs, manifest, flags = build_jobs(legs, limit)
    os.makedirs(CATALOG, exist_ok=True)
    old = {}
    if os.path.exists(MANIFEST):
        old = json.load(io.open(MANIFEST, encoding="utf-8"))
    old.update(manifest)
    io.open(MANIFEST, "w", encoding="utf-8", newline=NL).write(
        json.dumps(old, ensure_ascii=False, indent=1))
    try:
        os.makedirs(LOCK)
    except FileExistsError:
        print("[t462] замок %s занят - другой экземпляр уже идёт, выхожу" % LOCK, flush=True)
        return 0
    syms = sorted({s for s, _c in jobs.values()})
    print("[t462] ног %d, конфигов %d, слотов %d, флаги: %s -> %s"
          % (len(syms), len(jobs), slots, " ".join(flags), CATALOG), flush=True)
    try:
        res, fail = dispatch_multi_symbol(
            STUDY, jobs, DATE_FROM, DATE_TO, flags, CATALOG,
            remote_max_workers=slots,
            mem_per_worker_mb=max(mem_per_worker_for(s, DATE_FROM, DATE_TO) for s in syms),
            job_timeout=10800, allow_local_fallback=False)
    finally:
        try:
            os.rmdir(LOCK)
        except OSError:
            pass
    return study_exit(STUDY, res, fail)


def check(card: dict, rec: dict) -> dict:
    """Сошёлся ли перепрогон с паспортной карточкой, и есть ли в нём кривые."""
    pl = card.get("payload") or {}
    m = pl.get("metrics") or {}
    hc = pl.get("hourly_curves") or {}
    got = {"income": m.get("net_profit_liquidation"), "floor": m.get("equity_max_drawdown"),
           "trades": m.get("trades")}

    def near(a, b):
        return a is not None and b is not None and abs(float(a) - float(b)) <= TOL

    return {"income_ok": near(got["income"], rec.get("income")),
            "floor_ok": near(abs(got["floor"] or 0.0), abs(rec.get("floor") or 0.0)),
            "trades_ok": got["trades"] == rec.get("trades"),
            "curves": bool((hc.get("long") or {}).get("hour_epoch")),
            "cycles": len(pl.get("cycles") or []), "got": got}


def verify() -> int:
    from python_bridge.catalog import cardfile
    if not os.path.exists(MANIFEST):
        print("[t462] манифеста нет - прогона не было")
        return 1
    man = json.load(io.open(MANIFEST, encoding="utf-8"))
    ok = bad = missing = 0
    for key, m in sorted(man.items()):
        paths = [p for p in cardfile.card_paths(CATALOG)
                 if os.path.basename(p).split(".")[0] == key]
        if not paths:
            missing += 1
            continue
        c = check(cardfile.read_json(paths[0]), m["recorded"])
        # bool(): иначе "and" вернёт число циклов, и счёт сошедшихся станет суммой
        # циклов (поймано на мини-прогоне 25.09: "сошлось 2124 из 2")
        good = bool(c["income_ok"] and c["floor_ok"] and c["trades_ok"] and c["curves"]
                    and c["cycles"])
        ok += good
        bad += not good
        if not good or m.get("is_champion"):
            print("%-20s %s доход %s/%s пол %s/%s сделки %s/%s кривые %s циклов %d" % (
                key, "СОШЛОСЬ" if good else "НЕ СОШЛОСЬ",
                c["got"]["income"], m["recorded"]["income"],
                c["got"]["floor"], m["recorded"]["floor"],
                c["got"]["trades"], m["recorded"]["trades"],
                "есть" if c["curves"] else "НЕТ", c["cycles"]))
    print("[t462] сошлось %d, не сошлось %d, нет карточки %d из %d" % (ok, bad, missing, len(man)))
    return 0 if bad == 0 and missing == 0 else 1


def self_test() -> int:
    card = {"test_runs": [{"worker_flags": ["--a"], "period": ["2022-06-01", "2026-07-15"],
                           "net_profit_liquidation": 10.0, "equity_max_drawdown": 5.0,
                           "trades": 7}]}
    rec = recorded(card)
    assert rec["income"] == 10.0 and rec["floor"] == 5.0 and rec["trades"] == 7, rec
    res = {"payload": {"metrics": {"net_profit_liquidation": 10.004,
                                   "equity_max_drawdown": -5.0, "trades": 7},
                       "hourly_curves": {"long": {"hour_epoch": [1]}},
                       "cycles": [{"closed": True}]}}
    c = check(res, rec)
    assert c["income_ok"] and c["floor_ok"] and c["trades_ok"] and c["curves"], c
    res["payload"]["metrics"]["trades"] = 8
    assert not check(res, rec)["trades_ok"]
    res["payload"]["metrics"]["net_profit_liquidation"] = 10.5
    assert not check(res, rec)["income_ok"]
    assert "CADJPY" not in LEGS, "запрещённая нога не прогоняется"
    print("самопроверка t462_passport_curves: OK")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--plan", action="store_true")
    ap.add_argument("--mini", action="store_true", help="EURUSD: чемпион и ещё один")
    ap.add_argument("--run", action="store_true", help="все восемь ног")
    ap.add_argument("--verify", action="store_true")
    ap.add_argument("--slots", type=int, default=14)
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args()
    if a.self_test:
        return self_test()
    if a.verify:
        return verify()
    if a.plan:
        jobs, man, flags = build_jobs()
        by = {}
        for k, m in man.items():
            by[m["symbol"]] = by.get(m["symbol"], 0) + 1
        print("[t462] конфигов %d: %s" % (len(jobs), ", ".join(
            "%s %d" % kv for kv in sorted(by.items()))))
        print("[t462] флаги: %s" % " ".join(flags))
        return 0
    if a.mini:
        return run(("EURUSD",), limit=2, slots=2)
    if a.run:
        return run(LEGS, slots=a.slots)
    ap.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
