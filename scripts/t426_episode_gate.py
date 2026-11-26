# -*- coding: utf-8 -*-
"""T-426 п.3 В ДЕНЬГАХ: СКОЛЬКО ОТКРЫТИЙ ВОРОТА ОТМЕНИЛИ В ЭПИЗОДЕ И ЧТО ЭТО ДАЛО.

ОТКУДА. Микроскоп (t426_microscope.py) показал, сколько МИНУТ ворота волатильности были взведены в два худших
эпизода корпуса. Минуты не говорят, сколько ОТКРЫТИЙ это отменило и чего стоило: это знает только движок.
Четырёхлетняя рука off (T426_gate_run) считалась без сохранённых циклов, поэтому здесь отдельный короткий прогон.

ПОСТРОЕНИЕ. Девять ног, чей пол задал эпизод (T417_floor_lottery): E1 26-29.09.2022 - EURGBP, EURUSD, GBPUSD;
E2 05.08.2024 - AUDCHF, AUDJPY, CADCHF, EURCHF, GBPCHF, USDJPY. Окно - от 8 недель до первого дня эпизода до 4
недель после последнего, чистый старт, чемпион ноги, рецепт run_fixed_pass (своп+комиссия, стоп-аут+обрезка,
плечо 1:500), депозит 90 000, лента robo. Две руки: base - ворота как у чемпиона; off - vol_stop_trade_timing = 0
(документированное "не взводить", t426_gate_run.patch_for). Сравнение ПАРНОЕ на одном окне; груз на входе у
короткого окна иной, чем у четырёхлетнего прогона (T-470.3), и это сказано в отчёте.

ЧТО МЕРЯЕТСЯ: открытия корзин в дни эпизода (первый ордер в эти дни), доход ликвидации, пол движка, сделки,
капитал копилки и КОРЗИНА, которая его задаёт (t470_gauntlet.where_set: час гибели машины с 99.9% капитала и
корзина, открытая в этот час). Корзина, открытая ДО эпизода, означает, что запрет открывать новое по построению
не мог помочь - это предсказание (2) задачи от 23.09.

    python -X utf8 scripts/t426_episode_gate.py --self-test
    python -X utf8 scripts/t426_episode_gate.py
"""
# netprofit:ok - судит по net_profit_liquidation
# rank:ok - ранжирования нет: девять ног не отбираются, а сравниваются парно
import argparse
import datetime as dt
import io
import json
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (ROOT, os.path.join(ROOT, "scripts")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

DEPOSIT = 90000.0
CACHE = os.path.join(ROOT, "tick_cache")
LEAD_W, TAIL_W = 8, 4
LEGS = {"E1": ("EURGBP", "EURUSD", "GBPUSD"),
        "E2": ("AUDCHF", "AUDJPY", "CADCHF", "EURCHF", "GBPCHF", "USDJPY")}
ARMS = ("base", "off")
PART = os.path.join(ROOT, "logs", "t426_episode_gate.json")
OUT_TXT = os.path.join(ROOT, "docs", "reports", "T426_episode_gate.txt")
OUT_JSON = os.path.join(ROOT, "docs", "reports", "T426_episode_gate.json")


def episode_days(e: str) -> tuple:
    import t426_microscope as MS
    return tuple(dt.date.fromisoformat(d) for d in MS.EPISODES[e]["days"])


def window(e: str) -> tuple:
    ds = episode_days(e)
    return ds[0] - dt.timedelta(weeks=LEAD_W), ds[-1] + dt.timedelta(weeks=TAIL_W)


def opened_in(cycles: list, days: tuple) -> int:
    """Baskets whose FIRST order was opened on one of the episode's days."""
    ds = {str(d) for d in days}
    return sum(1 for c in cycles if str(c.get("open_time") or "")[:10] in ds)


def run_arm(ch: dict, e: str, arm: str) -> dict:
    import t426_gate_run as G
    import t470_gauntlet as W
    from python_bridge.catalog.store import RunCatalog
    from run_fixed_pass import run_fixed_pass
    d0, d1 = window(e)
    patch = G.patch_for("off", None) if arm == "off" else None
    t0 = time.time()
    sink = {}
    m = run_fixed_pass(RunCatalog(os.path.join(ROOT, "run_catalog", ch["catalog"])), ch["run_id"], ch["symbol"],
                       DEPOSIT, "none", date_from=str(d0), date_to=str(d1), save=False, require_cache=True,
                       cache_dir=CACHE, sink=sink, config_patch=patch)
    cyc = sink.get("cycles") if isinstance(sink.get("cycles"), list) else []
    row = {"symbol": ch["symbol"], "episode": e, "arm": arm, "window": "%s..%s" % (d0, d1),
           "income": float(m.get("net_profit_liquidation") or 0.0),
           "floor": abs(float(m.get("equity_max_drawdown") or 0.0)), "trades": m.get("trades"),
           "cycles": len(cyc), "opened_in_episode": opened_in(cyc, episode_days(e))}
    row.update(W.where_set(sink.get("hourly_curves") or m.get("hourly_curves"), cyc))
    bc = row.get("binding_cycle") or {}
    row["binding_before_episode"] = bool(bc.get("open")) and dt.date.fromisoformat(bc["open"]) < episode_days(e)[0]
    row["seconds"] = round(time.time() - t0, 1)
    print("[ворота-эпизод] %s %s %-4s: открытий в эпизоде %d, доход %.0f, пол %.0f, сделок %s, копилка %s "
          "(задана %s корзиной от %s), %.0f с" % (
              e, ch["symbol"], arm, row["opened_in_episode"], row["income"], row["floor"], row["trades"],
              row["capital_piggy"], row["bind_at"], bc.get("open"), row["seconds"]), flush=True)
    return row


def pair_verdict(b: dict, o: dict, tol: float = 0.01) -> str:
    """The leg's verdict for the gate (base) against off: the floor first - the gate is sold as protection."""
    fb, fo = b["floor"] or 1.0, o["floor"] or 1.0
    if abs(fb - fo) / max(fb, fo) < tol and abs(b["income"] - o["income"]) / max(abs(b["income"]), abs(o["income"]), 1.0) < tol:
        return "пополам"
    if fb < fo * (1 - tol):
        return "ворота выиграли"
    if fo < fb * (1 - tol):
        return "ворота проиграли"
    return "ворота выиграли" if b["income"] > o["income"] else "ворота проиграли"


def render(rows: dict) -> str:
    import provenance
    L = ["T-426 П.3 В ДЕНЬГАХ: СКОЛЬКО ОТКРЫТИЙ ВОРОТА ОТМЕНИЛИ В ДВУХ ХУДШИХ ЭПИЗОДАХ И ЧТО ЭТО ДАЛО",
         provenance.stamp(profile="рецепт run_fixed_pass: своп+комиссия, стоп-аут+обрезка, 0/0 задержка, плечо 1:500",
                          units={"ног": sum(len(v) for v in LEGS.values()), "рук": len(ARMS), "депозит": int(DEPOSIT)},
                          window="от %d недель до эпизода до %d недель после, чистый старт" % (LEAD_W, TAIL_W),
                          source="чемпионы ног (t414_cliff_map.champions), лента robo tick_cache"),
         "base - ворота как у чемпиона (15 пипсов, откат 60 с); off - vol_stop_trade_timing = 0. Пол - первый критерий.",
         "Груз на входе у короткого окна иной, чем у четырёхлетнего прогона: окно режет прошлое ноги (T-470.3).", ""]
    L.append("  %-3s %-7s %6s %6s %9s %9s %8s %8s %6s %6s %9s %9s  %-16s %s" % (
        "эп", "нога", "откр.b", "откр.o", "доход b", "доход o", "пол b", "пол o", "сд. b", "сд. o", "копилка b",
        "копилка o", "вердикт ворот", "корзина, задавшая копилку base"))
    won = lost = tied = 0
    old = 0
    n = 0
    for e, legs in LEGS.items():
        for s in legs:
            b, o = rows.get("%s|%s|base" % (e, s)), rows.get("%s|%s|off" % (e, s))
            if not b or not o:
                continue
            n += 1
            v = pair_verdict(b, o)
            won += v == "ворота выиграли"
            lost += v == "ворота проиграли"
            tied += v == "пополам"
            bc = b.get("binding_cycle") or {}
            old += bool(b.get("binding_before_episode"))
            L.append("  %-3s %-7s %6d %6d %9.0f %9.0f %8.0f %8.0f %6s %6s %9.0f %9.0f  %-16s %s %s, открыта %s%s" % (
                e, s, b["opened_in_episode"], o["opened_in_episode"], b["income"], o["income"], b["floor"], o["floor"],
                b["trades"], o["trades"], b.get("capital_piggy") or 0, o.get("capital_piggy") or 0, v,
                bc.get("levels"), bc.get("side"), bc.get("open"), " - ДО эпизода" if b.get("binding_before_episode") else ""))
    L += ["", "ПАРНЫЙ СЧЁТ ВОРОТ на окнах эпизодов: выиграли %d, проиграли %d, пополам %d из %d" % (won, lost, tied, n),
          "КОРЗИНА, ЗАДАВШАЯ КАПИТАЛ КОПИЛКИ, ОТКРЫТА ДО ЭПИЗОДА: у %d ног из %d" % (old, n)]
    return "\n".join(L) + "\n"


def self_test() -> int:
    assert window("E1") == (dt.date(2022, 8, 1), dt.date(2022, 10, 27)), window("E1")
    assert window("E2") == (dt.date(2024, 6, 10), dt.date(2024, 9, 2)), window("E2")
    cyc = [{"open_time": "2024-08-05 03:10:00"}, {"open_time": "2024-08-04 23:59:00"}, {"open_time": "2024-08-05"}]
    assert opened_in(cyc, (dt.date(2024, 8, 5),)) == 2
    b = {"floor": 1000.0, "income": 500.0}
    assert pair_verdict(b, {"floor": 1005.0, "income": 502.0}) == "пополам"
    assert pair_verdict(b, {"floor": 1500.0, "income": 900.0}) == "ворота выиграли"          # floor first
    assert pair_verdict(b, {"floor": 800.0, "income": 100.0}) == "ворота проиграли"
    assert sum(len(v) for v in LEGS.values()) == 9 and set(ARMS) == {"base", "off"}
    print("t426_episode_gate self-test: OK")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--mini", action="store_true", help="one leg, both arms")
    ap.add_argument("--report", action="store_true")
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()
    from t414_cliff_map import champions
    chs = {c["symbol"]: c for c in champions()}
    done = json.load(io.open(PART, encoding="utf-8")) if os.path.exists(PART) else {}
    todo = [(e, s) for e, legs in LEGS.items() for s in legs]
    if a.mini:
        todo = [("E1", "EURUSD")]
    if not a.report:
        for e, s in todo:
            if s not in chs:
                print("[ворота-эпизод] %s: чемпиона нет, пропуск" % s, flush=True)
                continue
            for arm in ARMS:
                key = "%s|%s|%s" % (e, s, arm)
                if key in done:
                    continue
                done[key] = run_arm(chs[s], e, arm)
                io.open(PART, "w", encoding="utf-8").write(json.dumps(done, ensure_ascii=False, indent=1, default=str))
    text = render(done)
    io.open(OUT_TXT, "w", encoding="utf-8").write(text)
    io.open(OUT_JSON, "w", encoding="utf-8").write(json.dumps(done, ensure_ascii=False, indent=1, default=str))
    print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
