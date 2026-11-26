# -*- coding: utf-8 -*-
"""T-582 / T-581: THE SCHEDULE LOOK-AHEAD - the card's own pipeline with the supervisor schedule stamped CAUSALLY, against the card and against the static set.

WHY. Every catalog card, champion, passport and 'income / floor' number was computed in the ADAPTIVE mode: a schedule of settings (ADX gate, step / take / lot by volatility) built by
`python_bridge.precompute_backtest_overrides.build_schedule_rows`. Each row is stamped with the OPEN time of its bar but is computed from the bar's FULL range (high, low, close), and the engine
applies a row from its stamp on (`SettingsSchedule.index_for_time` = the latest row whose time <= now): inside an hour the settings already know that hour's range (a 100-pip spike inside bar k changes
grid_step 25 -> 54, multi_lots_factor 1.359 -> 1.0, take_proffit 18 -> 39 one second after bar k opens; cloud review rv-bridge-2 H9 and the independent reader K1 of T-581). The live bots are static and
have no schedule. How much of the card's money is that look-ahead is NOT measured: this instrument measures it.

WHAT IT DOES.
  --run --pair P [--pair Q ...]   one card-profile run per pair (scripts/t556_static_twin.run_card_twin with the schedule ON, the card's own flags and tape), with `build_schedule_rows` replaced for
                                  that run only by a wrapper that adds one bar length (the config's own timeframe) to the stamp of every row: the reading of bar k becomes known when bar k has CLOSED.
                                  No file of python_bridge is edited (the wrapper lives in this process). The document goes to run_catalog/T581_SHIFT_<PAIR>/shifted.json.gz. A run in which the wrapper
                                  was never called is REFUSED (the changed path did not fire).
  --report [--write]              three arms side by side per pair - card (control.json.gz of T-556.7, the schedule as it is), shifted (this run), static (twin.json.gz) - with the income by liquidation,
                                  the cycles, the unclosed ones and the deepest and oldest of them; then the paired counts. Written to docs/reports/T581_schedule_shift.txt.
  --self-test

    python -X utf8 scripts/t581_schedule_shift.py --run --pair NZDCHF
    python -X utf8 scripts/t581_schedule_shift.py --report --write
"""
# table:ok - the rows are paired by pair on one tape, split into closed and unclosed, and carry the cycles column; the verdict is a comparison of three arms, not a lever table
from __future__ import annotations

import argparse
import contextlib
import datetime as dt
import importlib
import os
import statistics
import sys
import types

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS = os.path.join(ROOT, "scripts")
for _p in (ROOT, SCRIPTS):
    if _p not in sys.path:
        sys.path.insert(0, _p)

PAIRS = ("AUDCAD", "EURCAD", "EURUSD", "GBPCAD", "NZDCHF", "NZDUSD", "USDJPY")
OUT = os.path.join(ROOT, "docs", "reports", "T581_schedule_shift.txt")
SHIFT_DIR = "T581_SHIFT_"
MODULE = "python_bridge.precompute_backtest_overrides"
MATERIAL = 0.10


def shifted_path(pair: str, root: str = ROOT) -> str:
    return os.path.join(root, "run_catalog", SHIFT_DIR + pair.upper(), "shifted.json.gz")


def shift_rows(rows: list, step: int) -> list:
    """The same rows with `step` seconds added to every stamp; the input is not touched, every other key stays."""
    return [dict(r, time=int(r["time"]) + int(step)) for r in rows]


def make_wrapper(orig, module, record: dict):
    """The replacement of build_schedule_rows: the original rows, each stamped one bar later (the bar length is the config's own timeframe in minutes x 60). `record` collects the evidence that the
    path fired: the number of calls, the step, the first stamp before and after."""
    def wrapper(cfg, df, pip_size):
        rows = orig(cfg, df, pip_size)
        step = int(module._TF_MINUTES[cfg.timeframe]) * 60
        out = shift_rows(rows, step)
        record["calls"] = record.get("calls", 0) + 1
        record["step"] = step
        record["first_before"] = int(rows[0]["time"])
        record["first_after"] = int(out[0]["time"])
        record["rows"] = len(rows)
        return out
    return wrapper


@contextlib.contextmanager
def patched(module, record: dict):
    """Inside the block `module.build_schedule_rows` is the causal wrapper; on leaving (also on an exception) the original is put back."""
    if not hasattr(module, "build_schedule_rows") or not hasattr(module, "_TF_MINUTES"):
        raise RuntimeError("the module has no build_schedule_rows / _TF_MINUTES: nothing to replace")
    orig = module.build_schedule_rows
    module.build_schedule_rows = make_wrapper(orig, module, record)
    try:
        yield record
    finally:
        module.build_schedule_rows = orig


def run_pair(pair: str, twin_runner=None, module=None, root: str = ROOT, log=print) -> dict:
    """One causal-schedule card-profile run. `twin_runner(pair, out=..., schedule='on')` is t556_static_twin.run_card_twin; `module` is the module whose builder is replaced."""
    if twin_runner is None:
        import t556_static_twin as ST
        twin_runner = ST.run_card_twin
    if module is None:
        module = importlib.import_module(MODULE)
    record: dict = {}
    out = shifted_path(pair, root)
    with patched(module, record):
        res = twin_runner(pair, out=out, schedule="on", log=log)
    if not record.get("calls"):
        raise SystemExit("ОТКАЗ: подмена расписания не сработала (build_schedule_rows не вызывался): прогон %s НЕ причинный, документ %s нельзя читать" % (pair, out))
    log("%s: расписание причинное: строк %d, сдвиг %d с (первая метка %d -> %d), вызовов построителя %d" % (pair, record["rows"], record["step"], record["first_before"], record["first_after"], record["calls"]))
    return {"pair": pair, "path": out, "record": record, "result": res}


def batch_commands(pairs: list) -> list:
    """One command per pair, each a separate process of this script (the memory of a four-year run goes back to the system between pairs), in the order given."""
    return [[sys.executable, "-u", "-X", "utf8", os.path.join(SCRIPTS, "t581_schedule_shift.py"), "--run", "--pair", p.upper()] for p in pairs]


def run_batch(pairs: list, runner=None, log=print) -> int:
    """The pairs ONE at a time; a run that fails stops the batch with its exit code (the later pairs are not started)."""
    if runner is None:
        import subprocess
        runner = subprocess.run
    for cmd in batch_commands(pairs):
        log("[batch] " + " ".join(cmd[4:]))
        rc = runner(cmd, cwd=ROOT).returncode
        if rc:
            log("[batch] STOPPED: exit %d" % rc)
            return rc
    log("[batch] done: %s" % " ".join(p.upper() for p in pairs))
    return 0


def hang(doc: dict) -> dict:
    """The unclosed cycles of a document: how many, the deepest (levels) and the oldest (days from its opening to the end of the tape)."""
    pl = doc["payload"]
    end = dt.datetime.fromisoformat(pl["date_to"])
    openc = [c for c in pl["cycles"] if not c.get("closed")]
    if not openc:
        return {"n": 0, "deepest": 0, "oldest_days": 0.0}
    oldest = min(dt.datetime.fromisoformat(c["open_time"]) for c in openc)
    return {"n": len(openc), "deepest": max(int(c["levels"]) for c in openc), "oldest_days": (end - oldest).total_seconds() / 86400.0}


def compare(pairs=PAIRS, root: str = ROOT, loader=None) -> dict:
    """Per pair the three arms; a pair with a missing or unreadable document, other windows or other tapes is refused with the reason."""
    import t581_twin_money as TM
    loader = loader or TM.load
    rows, refused = [], []
    for p in pairs:
        arms = {"card": loader(TM.doc_path(p, "control", root)), "static": loader(TM.doc_path(p, "twin", root)), "shifted": loader(shifted_path(p, root))}
        missing = [a for a, d in arms.items() if d is None]
        if missing:
            refused.append((p, "нет документа: %s" % ", ".join(missing)))
            continue
        wins = {a: (d["payload"]["date_from"], d["payload"]["date_to"], d["payload"].get("tick_cache_sha256")) for a, d in arms.items()}
        if len(set(wins.values())) != 1:
            refused.append((p, "окна или ленты трёх рук различаются"))
            continue
        marks = {a: (d.get("twin") or {}).get("schedule") for a, d in arms.items()}
        if marks != {"card": "on", "static": "off", "shifted": "on"}:
            refused.append((p, "отметки расписания рук не те: %s" % marks))
            continue
        rows.append({"pair": p, "money": {a: TM.money(d) for a, d in arms.items()}, "hang": {a: hang(d) for a, d in arms.items()}})
    return {"rows": rows, "refused": refused}


def verdict(rows: list) -> dict:
    """The paired counts that predict_1011g of T-582 names: how many pairs move by more than MATERIAL, the median of shifted / card, how many pairs have the shifted arm closer to the static one than to the card."""
    ratios, material, closer = [], 0, 0
    for r in rows:
        card, sh, st = r["money"]["card"]["liq"], r["money"]["shifted"]["liq"], r["money"]["static"]["liq"]
        if abs(card) > 1e-9:
            ratios.append(sh / card)
            if abs(sh - card) > MATERIAL * abs(card):
                material += 1
        if abs(sh - st) < abs(sh - card):
            closer += 1
    return {"n": len(rows), "material": material, "median_ratio": (statistics.median(ratios) if ratios else None), "closer_to_static": closer}


def _n(x: float) -> str:
    return "{:,}".format(int(round(x))).replace(",", " ")


def _r(a: float, b: float) -> str:
    return "-" if abs(b) < 1e-9 else "x%.2f" % (a / b)


def render(res: dict, when: str | None = None) -> str:
    when = when or dt.datetime.now().strftime("%d.%m.%Y %H:%M")
    rows, refused = res["rows"], res["refused"]
    L = ["T-582: РАСПИСАНИЕ НАДЗИРАТЕЛЯ С ПРИЧИННОЙ МЕТКОЙ ПРОТИВ КАРТОЧКИ И ПРОТИВ СТАТИЧНОГО НАБОРА (одна лента, карточные флаги)",
         "ПРОИСХОЖДЕНИЕ: scripts/t581_schedule_shift.py, %s; руки: карточка = run_catalog/T556_TWINC_<ПАРА>/control.json.gz (расписание как есть, повторяет карточку), статичная = twin.json.gz (расписание выключено), причинная = run_catalog/T581_SHIFT_<ПАРА>/shifted.json.gz (то же расписание, метка строки = метка бара + длина бара); только чтение" % when,
         "единицы - единицы счёта движка, депозит карточки 90 000; окно и лента у трёх рук каждой пары одни; доход при ликвидации = закрытые циклы + плавающий результат незакрытых на конец ленты.",
         "",
         "  пара     | доход при ликвидации: карточка  причинная  статичная | причинная к карточной | циклов: карт.  причинн.  статич. | незакрытых/глубже/старше (сут): карточка | причинная | статичная"]
    for r in rows:
        m, h = r["money"], r["hang"]
        L.append("  %-8s | %12s %11s %10s | %12s | %13d %9d %8d | %s | %s | %s" % (
            r["pair"], _n(m["card"]["liq"]), _n(m["shifted"]["liq"]), _n(m["static"]["liq"]), _r(m["shifted"]["liq"], m["card"]["liq"]),
            m["card"]["cycles"], m["shifted"]["cycles"], m["static"]["cycles"],
            *["%d/%d/%d" % (h[a]["n"], h[a]["deepest"], round(h[a]["oldest_days"])) for a in ("card", "shifted", "static")]))
    v = verdict(rows)
    L.append("")
    if rows:
        L.append("парные счёты (%d пар): причинная отличается от карточной больше чем на %d%% на %d парах; медиана причинная к карточной %s; причинная ближе к статичной, чем к карточной, на %d парах" % (
            v["n"], round(MATERIAL * 100), v["material"], "-" if v["median_ratio"] is None else "x%.2f" % v["median_ratio"], v["closer_to_static"]))
        tot = {a: sum(r["money"][a]["liq"] for r in rows) for a in ("card", "shifted", "static")}
        L.append("все пары вместе: карточка %s, причинная %s, статичная %s; причинная к карточной %s, статичная к карточной %s" % (
            _n(tot["card"]), _n(tot["shifted"]), _n(tot["static"]), _r(tot["shifted"], tot["card"]), _r(tot["static"], tot["card"])))
    for p, why in refused:
        L.append("ОТКАЗ по паре %s: %s" % (p, why))
    L += ["",
          "ЧИТАТЬ ТАК. Карточка и все сертификаты - адаптивное расписание, которое внутри часа знает диапазон этого часа. Причинная рука убирает ровно это (строка расписания вступает в силу, когда бар закрыт), остальное тоже самое. Что причинная рука теряет против карточки - деньги, которые давал просмотр вперёд.",
          "Пола у рук здесь нет (кривая плавающего не сохранена); отношение дохода к полу по этой таблице не получить. ГРАНИЦА КОРПУСА: одна лента на пару, пары зависимы общими событиями; зависший цикл - событие, а не частота.",
          "ДОЛГ T-346: плавающий результат незакрытого цикла записан движком как есть (накопленный своп за ночи висения мог не войти)."]
    return "\n".join(L) + "\n"


def run_report(write: bool = False, root: str = ROOT, out: str = OUT, loader=None) -> str:
    text = render(compare(PAIRS, root, loader))
    if write:
        with open(out, "w", encoding="utf-8", newline="\n") as f:
            f.write(text)
    return text


def self_test() -> int:
    import gzip
    import json
    import shutil
    import tempfile
    import t581_twin_money as TM

    # ---- shift_rows: every stamp moves by the step, the rest stays, the input is not touched
    src = [{"time": 1000, "long": {"a": 1}, "short": {"a": 2}}, {"time": 4600, "long": {"a": 3}, "short": {"a": 4}}]
    keep = json.dumps(src)
    out = shift_rows(src, 3600)
    assert [r["time"] for r in out] == [4600, 8200] and out[0]["long"] == {"a": 1} and out[1]["short"] == {"a": 4}, out
    assert json.dumps(src) == keep, "the input rows were changed"
    assert [r["time"] for r in shift_rows(src, 0)] == [1000, 4600] and shift_rows([], 5) == []

    # ---- the wrapper and the context manager on a fake module
    def fake_module():
        m = types.SimpleNamespace()
        m._TF_MINUTES = {"H1": 60, "M30": 30, "D1": 1440}
        m.calls = []

        def build(cfg, df, pip):
            m.calls.append((cfg.timeframe, df, pip))
            return [{"time": 7200, "long": {}, "short": {}}, {"time": 10800, "long": {}, "short": {}}]
        m.build_schedule_rows = build
        return m

    m = fake_module()
    orig = m.build_schedule_rows
    rec: dict = {}
    with patched(m, rec):
        assert m.build_schedule_rows is not orig
        rows = m.build_schedule_rows(types.SimpleNamespace(timeframe="H1"), "df", 0.5)
        assert [r["time"] for r in rows] == [10800, 14400], rows
        rows2 = m.build_schedule_rows(types.SimpleNamespace(timeframe="M30"), "df", 0.5)
        assert [r["time"] for r in rows2] == [9000, 12600], rows2
        rows3 = m.build_schedule_rows(types.SimpleNamespace(timeframe="D1"), "df", 0.5)
        assert [r["time"] for r in rows3] == [7200 + 86400, 10800 + 86400], rows3
    assert m.build_schedule_rows is orig, "the original builder was not put back"
    assert m.calls == [("H1", "df", 0.5), ("M30", "df", 0.5), ("D1", "df", 0.5)], m.calls
    assert rec["calls"] == 3 and rec["step"] == 86400 and rec["first_before"] == 7200 and rec["first_after"] == 7200 + 86400 and rec["rows"] == 2, rec
    try:
        with patched(m, {}):
            raise ValueError("boom")
    except ValueError:
        pass
    assert m.build_schedule_rows is orig, "not restored after an exception"
    try:
        with patched(types.SimpleNamespace(_TF_MINUTES={}), {}):
            raise AssertionError("a module without the builder must be refused")
    except RuntimeError:
        pass
    try:
        with patched(types.SimpleNamespace(build_schedule_rows=lambda *a: []), {}):
            raise AssertionError("a module without _TF_MINUTES must be refused")
    except RuntimeError:
        pass

    # ---- run_pair: the stub runner calls the builder once; the evidence is recorded; a runner that never calls it is refused
    root = tempfile.mkdtemp(prefix="t581s_")
    try:
        m2 = fake_module()
        seen = {}

        def good_runner(pair, out=None, schedule=None, log=print):
            seen.update(pair=pair, out=out, schedule=schedule)
            m2.build_schedule_rows(types.SimpleNamespace(timeframe="H1"), "df", 1.0)
            return {"cycles": 5}
        lines = []
        r = run_pair("nzdchf", good_runner, m2, root, log=lines.append)
        assert seen["pair"] == "nzdchf" and seen["schedule"] == "on" and seen["out"] == shifted_path("nzdchf", root), seen
        assert r["record"]["step"] == 3600 and r["record"]["first_after"] == 10800 and r["result"] == {"cycles": 5}, r
        assert any("причинное" in x and "3600" in x for x in lines), lines

        def lazy_runner(pair, out=None, schedule=None, log=print):
            return {"cycles": 5}
        try:
            run_pair("nzdchf", lazy_runner, fake_module(), root, log=lambda *a: None)
            raise AssertionError("a run without a call of the builder must be refused")
        except SystemExit as e:
            assert "подмена расписания не сработала" in str(e), e

        # ---- hang()
        doc = {"payload": {"date_to": "2026-01-11T00:00:00", "cycles": [
            {"closed": True, "levels": 9, "open_time": "2026-01-01T00:00:00"},
            {"closed": False, "levels": 4, "open_time": "2026-01-06T00:00:00"},
            {"closed": False, "levels": 11, "open_time": "2026-01-02T12:00:00"}]}}
        h = hang(doc)
        assert h["n"] == 2 and h["deepest"] == 11 and abs(h["oldest_days"] - 8.5) < 1e-9, h
        assert hang({"payload": {"date_to": "2026-01-11T00:00:00", "cycles": [{"closed": True, "levels": 3, "open_time": "2026-01-01T00:00:00"}]}}) == {"n": 0, "deepest": 0, "oldest_days": 0.0}

        # ---- compare / verdict on synthetic documents with DIFFERENT numbers per arm (a swapped arm is seen)
        def mk(path, cycles, sched, df="2022-06-01T00:00:00", dto="2026-07-15T00:00:00", sha="aa"):
            os.makedirs(os.path.dirname(path), exist_ok=True)
            doc = {"payload": {"cycles": cycles, "date_from": df, "date_to": dto, "tick_cache_sha256": sha}, "twin": {"schedule": sched}}
            with gzip.open(path, "wt", encoding="utf-8") as f:
                json.dump(doc, f)

        def cy(profit, closed=True, levels=2, opened="2022-06-02T00:00:00"):
            return {"profit": profit, "closed": closed, "levels": levels, "open_time": opened}
        # AAA: card 100, shifted 60, static 40 (shifted closer to static: |60-40|=20 < |60-100|=40; moves 40%)
        mk(TM.doc_path("AAA", "control", root), [cy(100)], "on")
        mk(shifted_path("AAA", root), [cy(60)], "on")
        mk(TM.doc_path("AAA", "twin", root), [cy(40)], "off")
        # BBB: card 100, shifted 105, static 400 (shifted closer to the card; moves 5%)
        mk(TM.doc_path("BBB", "control", root), [cy(100)], "on")
        mk(shifted_path("BBB", root), [cy(105)], "on")
        mk(TM.doc_path("BBB", "twin", root), [cy(400)], "off")
        # CCC: card 200, shifted 100 + a hung cycle -60 (liq 40), static -300 (hung): moves 80%, closer to the static? |40+300|=340 vs |40-200|=160 -> NO
        mk(TM.doc_path("CCC", "control", root), [cy(200)], "on")
        mk(shifted_path("CCC", root), [cy(100), cy(-60, False, 12, "2022-06-10T00:00:00")], "on")
        mk(TM.doc_path("CCC", "twin", root), [cy(-300, False, 15, "2022-06-05T00:00:00")], "off")
        # DDD: shifted document missing; EEE: windows differ; FFF: wrong schedule mark on the static arm; GGG: card liq zero
        mk(TM.doc_path("DDD", "control", root), [cy(1)], "on")
        mk(TM.doc_path("DDD", "twin", root), [cy(1)], "off")
        mk(TM.doc_path("EEE", "control", root), [cy(1)], "on")
        mk(TM.doc_path("EEE", "twin", root), [cy(1)], "off")
        mk(shifted_path("EEE", root), [cy(1)], "on", dto="2026-07-01T00:00:00")
        mk(TM.doc_path("FFF", "control", root), [cy(1)], "on")
        mk(TM.doc_path("FFF", "twin", root), [cy(1)], "on")
        mk(shifted_path("FFF", root), [cy(1)], "on")
        mk(TM.doc_path("GGG", "control", root), [cy(4), cy(-4)], "on")
        mk(shifted_path("GGG", root), [cy(7)], "on")
        mk(TM.doc_path("GGG", "twin", root), [cy(2)], "off")
        res = compare(("AAA", "BBB", "CCC", "DDD", "EEE", "FFF", "GGG"), root)
        got = {r["pair"]: r for r in res["rows"]}
        ref = dict(res["refused"])
        assert set(got) == {"AAA", "BBB", "CCC", "GGG"}, sorted(got)
        assert set(ref) == {"DDD", "EEE", "FFF"}, sorted(ref)
        assert "нет документа: shifted" in ref["DDD"] and "различаются" in ref["EEE"] and "отметки расписания" in ref["FFF"], ref
        assert (got["AAA"]["money"]["card"]["liq"], got["AAA"]["money"]["shifted"]["liq"], got["AAA"]["money"]["static"]["liq"]) == (100.0, 60.0, 40.0), got["AAA"]["money"]
        assert abs(got["CCC"]["money"]["shifted"]["liq"] - 40.0) < 1e-9 and got["CCC"]["hang"]["shifted"]["deepest"] == 12 and got["CCC"]["hang"]["static"]["deepest"] == 15, got["CCC"]
        assert got["CCC"]["hang"]["card"]["n"] == 0 and got["CCC"]["hang"]["static"]["n"] == 1
        v = verdict([got[p] for p in ("AAA", "BBB", "CCC")])
        assert v["n"] == 3 and v["material"] == 2 and v["closer_to_static"] == 1, v
        assert abs(v["median_ratio"] - 0.6) < 1e-9, v           # the ratios shifted / card are 0.6, 1.05, 0.2 -> the median 0.6
        vg = verdict([got["GGG"]])
        assert vg["material"] == 0 and vg["median_ratio"] is None and vg["closer_to_static"] == 1, vg      # card liq 0: no ratio and no material count; |7-2| = 5 < |7-0| = 7: closer to the static one
        assert verdict([])["median_ratio"] is None and verdict([])["n"] == 0
        # the boundary of 'material': exactly 10% is NOT material, 10.1% is
        edge = {"money": {"card": {"liq": 100.0}, "shifted": {"liq": 110.0}, "static": {"liq": 0.0}}}
        edge2 = {"money": {"card": {"liq": 100.0}, "shifted": {"liq": 110.2}, "static": {"liq": 0.0}}}
        assert verdict([edge])["material"] == 0 and verdict([edge2])["material"] == 1
        # the boundary of a 'zero' card: 1e-9 and below gives no ratio, above it a ratio
        def one(c, s, t):
            return {"money": {"card": {"liq": c}, "shifted": {"liq": s}, "static": {"liq": t}}}
        assert verdict([one(1e-9, 3e-9, 0.0)])["median_ratio"] is None and verdict([one(5e-10, 3e-9, 0.0)])["median_ratio"] is None
        assert abs(verdict([one(1.5e-9, 3e-9, 0.0)])["median_ratio"] - 2.0) < 1e-9
        # 'closer to the static arm' is strict (a tie is not closer) and compares with the CARD, not with its mirror: shifted = card, static elsewhere -> never closer
        assert verdict([one(100.0, 60.0, 20.0)])["closer_to_static"] == 0        # |60-20| = |60-100| = 40: a tie
        assert verdict([one(100.0, 100.0, 50.0)])["closer_to_static"] == 0       # the shifted arm IS the card
        assert verdict([one(100.0, 60.0, 30.0)])["closer_to_static"] == 1        # |60-30| = 30 < 40
        # the ratio helper and the number helper
        assert _r(5.0, 0.0) == "-" and _r(-30.0, 100.0) == "x-0.30" and _n(-34510.4) == "-34 510" and _n(21483.0) == "21 483" and _n(12.0) == "12"
        assert _r(1.0, 5e-10) == "-" and _r(1.0, 1e-9) == "x1000000000.00" and _r(1.0, 1.5e-9) == "x666666666.67"
        # render
        text = render(res, when="01.01.2026 00:00")
        assert "ОТКАЗ по паре DDD" in text and "ОТКАЗ по паре FFF" in text and "01.01.2026 00:00" in text.split("\n")[1], text[:400]
        assert "парные счёты (4 пар)" in text and "nan" not in text.lower(), text
        assert "больше чем на 10% на 2 парах" in text and "медиана причинная к карточной x0.60" in text and "ближе к статичной, чем к карточной, на 2 парах" in text, text
        assert "причинная к карточной" in text and text.count("\n") > 10
        tx = render({"rows": [], "refused": []}, when="x")
        assert "парные счёты" not in tx and "ЧИТАТЬ ТАК" in tx
        # report writing: default does not write, --write does
        out_ok = os.path.join(root, "rep.txt")
        out_no = os.path.join(root, "rep_no.txt")
        # PAIRS is the real list: with the synthetic root every real pair is refused, which is itself a check of the refusal path
        t_no = run_report(False, root, out_no)
        assert not os.path.exists(out_no) and "ОТКАЗ по паре NZDCHF" in t_no, t_no[:300]
        t_ok = run_report(True, root, out_ok)
        assert os.path.exists(out_ok) and open(out_ok, encoding="utf-8").read() == t_ok
        out_def = os.path.join(root, "rep_default.txt")
        run_report(root=root, out=out_def)
        assert not os.path.exists(out_def), "run_report wrote a file although write was not asked"
        # batch_commands / run_batch: one command per pair in the given order, upper-cased, each its own process; the first failure stops the rest
        cmds = batch_commands(["eurusd", "NZDUSD"])
        assert [c[-1] for c in cmds] == ["EURUSD", "NZDUSD"] and all(c[-3:-1] == ["--run", "--pair"] and c[0] == sys.executable and c[4].endswith("t581_schedule_shift.py") for c in cmds), cmds
        assert batch_commands([]) == []

        class Done:
            def __init__(self, rc):
                self.returncode = rc
        ran = []

        def ok_runner(cmd, cwd=None):
            ran.append((cmd[-1], cwd))
            return Done(0)
        logs = []
        assert run_batch(["eurusd", "nzdusd"], ok_runner, logs.append) == 0 and ran == [("EURUSD", ROOT), ("NZDUSD", ROOT)], ran
        assert logs[0].startswith("[batch] ") and logs[0].endswith("t581_schedule_shift.py --run --pair EURUSD") and logs[-1] == "[batch] done: EURUSD NZDUSD", logs
        ran.clear()

        def bad_runner(cmd, cwd=None):
            ran.append(cmd[-1])
            return Done(3 if cmd[-1] == "NZDUSD" else 0)
        logs = []
        assert run_batch(["eurusd", "nzdusd", "audcad"], bad_runner, logs.append) == 3 and ran == ["EURUSD", "NZDUSD"], ran
        assert logs[-1] == "[batch] STOPPED: exit 3", logs
        # the command line: the refusals come before any run; a valid list reaches run_pair once per pair, upper-cased
        saved_argv, saved_run, saved_batch = sys.argv, globals()["run_pair"], globals()["run_batch"]
        calls = []
        try:
            globals()["run_pair"] = lambda p, *a, **k: calls.append(p)
            sys.argv = ["x", "--run"]
            try:
                main()
                raise AssertionError("--run without --pair must be refused")
            except SystemExit as e:
                assert "без --pair" in str(e) and not calls, (e, calls)
            sys.argv = ["x", "--run", "--pair", "FOO"]
            try:
                main()
                raise AssertionError("a pair outside the T-556 list must be refused")
            except SystemExit as e:
                assert "не из списка" in str(e) and not calls, (e, calls)
            sys.argv = ["x", "--run", "--pair", "nzdchf", "--pair", "EURUSD"]
            assert main() == 0 and calls == ["NZDCHF", "EURUSD"], calls
            # the batch: its refusals, and the pairs handed to run_batch as given
            batches = []
            globals()["run_batch"] = lambda pairs, *a, **k: batches.append(list(pairs)) or 7
            sys.argv = ["x", "--batch"]
            try:
                main()
                raise AssertionError("--batch without --pair must be refused")
            except SystemExit as e:
                assert "--batch без --pair" in str(e) and not batches, (e, batches)
            sys.argv = ["x", "--batch", "--pair", "NOPE"]
            try:
                main()
                raise AssertionError("a pair outside the list must be refused in the batch too")
            except SystemExit as e:
                assert "не из списка" in str(e) and not batches, (e, batches)
            sys.argv = ["x", "--batch", "--pair", "eurusd", "--pair", "NZDUSD"]
            assert main() == 7 and batches == [["eurusd", "NZDUSD"]] and calls == ["NZDCHF", "EURUSD"], (batches, calls)
        finally:
            globals()["run_batch"] = saved_batch
            sys.argv, globals()["run_pair"] = saved_argv, saved_run
    finally:
        shutil.rmtree(root, ignore_errors=True)
    print("t581_schedule_shift self-test: OK")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--run", action="store_true", help="run the causal-schedule card-profile run for each --pair")
    ap.add_argument("--pair", action="append", default=[], help="a pair (repeatable)")
    ap.add_argument("--batch", action="store_true", help="run the --pair list one pair at a time, each in its own process")
    ap.add_argument("--report", action="store_true", help="print the three-arm table")
    ap.add_argument("--write", action="store_true", help="with --report: write docs/reports/T581_schedule_shift.txt")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args()
    if a.self_test:
        return self_test()
    sys.stdout.reconfigure(encoding="utf-8")
    if a.run or a.batch:
        if not a.pair:
            raise SystemExit("ОТКАЗ: --run без --pair" if a.run else "ОТКАЗ: --batch без --pair")
        for p in a.pair:
            if p.upper() not in PAIRS:
                raise SystemExit("ОТКАЗ: пара %s не из списка T-556 %s" % (p, ", ".join(PAIRS)))
        if a.batch:
            return run_batch(a.pair)
        for p in a.pair:
            run_pair(p.upper())
        return 0
    if a.report:
        print(run_report(write=a.write))
        return 0
    ap.print_help()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
