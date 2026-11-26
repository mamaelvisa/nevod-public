# -*- coding: utf-8 -*-
"""T-582 / T-581: THE CERTIFIED KPI OF THE THREE ARMS - card, causal schedule, static set - read from the metrics of the card-profile run itself.

WHY. scripts/t581_schedule_shift.py compares the INCOME of the three arms from the cycle lists; the project's headline number is a RATIO: net_profit_liquidation / equity_max_drawdown
(python_bridge/passport_objective.py, scripts/t215_champions_update.py: all 22 registry scores are exactly this). The cycle lists do not carry the drawdown. This instrument re-runs an
arm through the same route (scripts/t556_static_twin.run_card_twin: the card's own pipeline and flags) and keeps the SCALAR metrics of the trial, so the ratio of the card, of the causal schedule
(build_schedule_rows stamped one bar later) and of the static set can be put side by side on one tape. The 'card' arm is also a control: its ratio must equal the registered one.

    python -X utf8 scripts/t581_arm_kpi.py --run --pair NZDCHF --arm card        # one arm of one pair (about 1-10 minutes, 4-10 GB)
    python -X utf8 scripts/t581_arm_kpi.py --batch --pairs NZDCHF,EURUSD --arms card,static,shifted     # each (pair, arm) in its own process, one at a time
    python -X utf8 scripts/t581_arm_kpi.py --report --write                       # docs/reports/T581_arm_kpi.txt
    python -X utf8 scripts/t581_arm_kpi.py --self-test
"""
# table:ok - the rows are paired by pair on one tape; the numerator and the denominator stand in every row beside their ratio and the trades; the verdict is a comparison of three arms, not a lever table
from __future__ import annotations

import argparse
import contextlib
import datetime as dt
import json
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
ARMS = ("card", "shifted", "static")
OUT = os.path.join(ROOT, "docs", "reports", "T581_arm_kpi.txt")
SHIFT_DIR = "T581_SHIFT_"
NUM_KEY = "net_profit_liquidation"
DEN_KEY = "equity_max_drawdown"


def arm_dir(pair: str, root: str = ROOT) -> str:
    return os.path.join(root, "run_catalog", SHIFT_DIR + pair.upper())


def doc_path(pair: str, arm: str, root: str = ROOT) -> str:
    return os.path.join(arm_dir(pair, root), arm + ".json.gz")


def metrics_path(pair: str, arm: str, root: str = ROOT) -> str:
    return os.path.join(arm_dir(pair, root), arm + ".metrics.json")


def scalars(res: dict, depth: int = 2, prefix: str = "") -> dict:
    """The scalar entries (numbers, strings, booleans, None) of a trial result, nested dicts flattened with a dotted key up to `depth` levels; lists and arrays are left out."""
    out: dict = {}
    for k, v in res.items():
        key = prefix + str(k)
        if isinstance(v, bool) or v is None or isinstance(v, (int, float, str)):
            out[key] = v
        elif isinstance(v, dict) and depth > 1:
            out.update(scalars(v, depth - 1, key + "."))
    return out


def pick(m: dict, key: str):
    """A metric by its plain name, or under any dotted prefix when the plain name is absent."""
    if key in m:
        return m[key]
    for k, v in m.items():
        if k.endswith("." + key):
            return v
    return None


def kpi(m: dict | None) -> float | None:
    """The certified ratio: liquidation income over the equity drawdown; None when either is missing or the drawdown is not positive."""
    if not m:
        return None
    num, den = pick(m, NUM_KEY), pick(m, DEN_KEY)
    if not isinstance(num, (int, float)) or not isinstance(den, (int, float)) or den <= 0:
        return None
    return float(num) / float(den)


REGISTRY = os.path.join(ROOT, "run_catalog", "T215_CHAMPIONS", "champions.json")
CONTROL_TOL = 1e-3


def registered_score(pair: str, path: str = REGISTRY):
    """The registered score of the pair's champion (champions.json of T-215: the certified ratio of its passport run), or None when the file, the pair or a numeric score is missing."""
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return None
    for e in data if isinstance(data, list) else []:
        if isinstance(e, dict) and str(e.get("symbol", "")).upper() == pair.upper():
            v = e.get("score")
            return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else None
    return None


def same_score(a: float, b: float) -> bool:
    """The control: the card arm's ratio equals the registered score within CONTROL_TOL of the registered one."""
    return abs(a - b) <= CONTROL_TOL * abs(b)


@contextlib.contextmanager
def capturing(st, store: dict):
    """Inside the block the trial runner of the twin module also remembers the result of its last call in `store['res']`."""
    orig = st.run_trial

    def wrapper(*a, **k):
        res = orig(*a, **k)
        store["res"] = res
        return res
    st.run_trial = wrapper
    try:
        yield store
    finally:
        st.run_trial = orig


def run_arm(pair: str, arm: str, st=None, ss=None, module=None, root: str = ROOT, log=print) -> dict:
    """One arm of one pair through the card's own route; the scalar metrics of the trial go to run_catalog/T581_SHIFT_<PAIR>/<arm>.metrics.json.
    card = schedule on as it is (the control); static = schedule off; shifted = schedule on with the builder replaced by the causal wrapper (refused when the wrapper was never called)."""
    if arm not in ARMS:
        raise SystemExit("ОТКАЗ: рука %r неизвестна, есть %s" % (arm, ", ".join(ARMS)))
    if st is None:
        import t556_static_twin as st
    if ss is None:
        import t581_schedule_shift as ss
    store: dict = {}
    record: dict = {}
    out = doc_path(pair, arm, root)
    schedule = "off" if arm == "static" else "on"
    with capturing(st, store):
        if arm == "shifted":
            import importlib
            mod = module if module is not None else importlib.import_module(ss.MODULE)
            with ss.patched(mod, record):
                st.run_card_twin(pair, out=out, schedule=schedule, log=log)
            if not record.get("calls"):
                raise SystemExit("ОТКАЗ: подмена расписания не сработала (build_schedule_rows не вызывался): рука shifted пары %s НЕ причинная" % pair)
        else:
            st.run_card_twin(pair, out=out, schedule=schedule, log=log)
    if "res" not in store:
        raise SystemExit("ОТКАЗ: прогон %s/%s не вернул результата (run_trial не вызывался)" % (pair, arm))
    m = scalars(store["res"])
    m["_pair"], m["_arm"], m["_schedule"] = pair.upper(), arm, schedule
    m["_made"] = dt.datetime.now().strftime("%d.%m.%Y %H:%M")
    if record:
        m["_shift_step_s"] = record.get("step")
    os.makedirs(os.path.dirname(metrics_path(pair, arm, root)), exist_ok=True)
    with open(metrics_path(pair, arm, root), "w", encoding="utf-8") as f:
        json.dump(m, f, ensure_ascii=False, indent=1, sort_keys=True)
    log("%s/%s: %s = %s, %s = %s, ratio %s -> %s" % (pair, arm, NUM_KEY, pick(m, NUM_KEY), DEN_KEY, pick(m, DEN_KEY), "-" if kpi(m) is None else "%.3f" % kpi(m), metrics_path(pair, arm, root)))
    return {"pair": pair, "arm": arm, "metrics": m, "record": record}


def batch_commands(pairs: list, arms: list) -> list:
    """One command per (pair, arm), pairs in the given order and the arms of a pair together, each its own process."""
    return [[sys.executable, "-u", "-X", "utf8", os.path.join(SCRIPTS, "t581_arm_kpi.py"), "--run", "--pair", p.upper(), "--arm", a] for p in pairs for a in arms]


def run_batch(pairs: list, arms: list, runner=None, log=print) -> int:
    if runner is None:
        import subprocess
        runner = subprocess.run
    for cmd in batch_commands(pairs, arms):
        log("[batch] " + " ".join(cmd[4:]))
        rc = runner(cmd, cwd=ROOT).returncode
        if rc:
            log("[batch] STOPPED: exit %d" % rc)
            return rc
    log("[batch] done: %s x %s" % (" ".join(p.upper() for p in pairs), " ".join(arms)))
    return 0


def load_metrics(pair: str, arm: str, root: str = ROOT):
    p = metrics_path(pair, arm, root)
    if not os.path.exists(p):
        return None
    try:
        with open(p, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def compare(pairs=PAIRS, root: str = ROOT, loader=load_metrics, registry=None) -> dict:
    """Per pair the three arms and the registered score of the champion (`registry(pair)`, default registered_score; None when there is none); a pair with a missing arm, a missing numerator or denominator,
    or a non-positive drawdown is listed with the reason and does not enter the counts."""
    registry = registered_score if registry is None else registry
    rows, refused = [], []
    for p in pairs:
        ms = {a: loader(p, a, root) for a in ARMS}
        miss = [a for a, m in ms.items() if m is None]
        if miss:
            refused.append((p, "нет метрик руки: %s" % ", ".join(miss)))
            continue
        bad = [a for a, m in ms.items() if kpi(m) is None]
        if bad:
            refused.append((p, "у руки нет числителя или знаменателя (или просадка не положительна): %s" % ", ".join(bad)))
            continue
        rows.append({"pair": p, "m": ms, "kpi": {a: kpi(m) for a, m in ms.items()}, "reg": registry(p)})
    return {"rows": rows, "refused": refused}


def verdict(rows: list) -> dict:
    """Paired counts: on how many pairs the causal arm has a lower ratio than the card; the static arm lower than the card; the median of causal / card and static / card over the pairs where the card ratio is positive."""
    lower_sh = sum(1 for r in rows if r["kpi"]["shifted"] < r["kpi"]["card"])
    lower_st = sum(1 for r in rows if r["kpi"]["static"] < r["kpi"]["card"])
    pos = [r for r in rows if r["kpi"]["card"] > 0]
    rs = [r["kpi"]["shifted"] / r["kpi"]["card"] for r in pos]
    rt = [r["kpi"]["static"] / r["kpi"]["card"] for r in pos]
    ctl = [r for r in rows if r.get("reg") is not None]
    return {"n": len(rows), "shifted_lower": lower_sh, "static_lower": lower_st, "median_shifted": statistics.median(rs) if rs else None, "median_static": statistics.median(rt) if rt else None,
            "control_n": len(ctl), "control_ok": sum(1 for r in ctl if same_score(r["kpi"]["card"], r["reg"]))}


def _n(x) -> str:
    return "-" if x is None else "{:,}".format(int(round(x))).replace(",", " ")


def _k(x) -> str:
    return "-" if x is None else "%.2f" % x


def render(res: dict, when: str | None = None) -> str:
    when = when or dt.datetime.now().strftime("%d.%m.%Y %H:%M")
    rows, refused = res["rows"], res["refused"]
    L = ["T-582: СЕРТИФИЦИРУЕМОЕ ОТНОШЕНИЕ (доход при ликвидации / просадка капитала по тикам) У ТРЁХ РУК: КАРТОЧКА, РАСПИСАНИЕ С ПРИЧИННОЙ МЕТКОЙ, СТАТИЧНЫЙ НАБОР",
         "ПРОИСХОЖДЕНИЕ: scripts/t581_arm_kpi.py, %s; метрики прогонов run_catalog/T581_SHIFT_<ПАРА>/<рука>.metrics.json (маршрут карточки: её флаги, лента, счёт 90 000, свопы и комиссия включены); только чтение" % when,
         "рука card - расписание как есть (контроль: её отношение должно равняться записанному в реестре); shifted - то же расписание, метка строки = метка бара + длина бара; static - расписание выключено, как у живых ботов.",
         "числитель = %s, знаменатель = %s (python_bridge/passport_objective.py); единицы счёта движка." % (NUM_KEY, DEN_KEY),
         "",
         "  пара     | карточка: доход   просадка  отношение | причинная: доход   просадка  отношение | статичная: доход   просадка  отношение | причинная к карт. | статичная к карт."]
    for r in rows:
        a = {x: (pick(r["m"][x], NUM_KEY), pick(r["m"][x], DEN_KEY)) for x in ARMS}
        c = r["kpi"]["card"]
        L.append("  %-8s | %12s %9s %9s | %14s %9s %9s | %14s %9s %9s | %15s | %s" % (
            r["pair"], _n(a["card"][0]), _n(a["card"][1]), _k(c), _n(a["shifted"][0]), _n(a["shifted"][1]), _k(r["kpi"]["shifted"]), _n(a["static"][0]), _n(a["static"][1]), _k(r["kpi"]["static"]),
            "-" if c <= 0 else "x%.2f" % (r["kpi"]["shifted"] / c), "-" if c <= 0 else "x%.2f" % (r["kpi"]["static"] / c)))
    v = verdict(rows)
    L.append("")
    if rows:
        L.append("парные счёты (%d пар): отношение причинной руки ниже карточного на %d парах, статичной - на %d парах; медиана причинная к карточной %s, статичная к карточной %s" % (
            v["n"], v["shifted_lower"], v["static_lower"], "-" if v["median_shifted"] is None else "x%.2f" % v["median_shifted"], "-" if v["median_static"] is None else "x%.2f" % v["median_static"]))
    ctl = [r for r in rows if r.get("reg") is not None]
    if ctl:
        L.append("КОНТРОЛЬ: рука card против записанного балла реестра чемпионов (допуск %.1f%%): равно на %d парах из %d" % (100 * CONTROL_TOL, v["control_ok"], v["control_n"]))
        for r in ctl:
            L.append("   %-8s рука %s, реестр %s, %s" % (r["pair"], _k(r["kpi"]["card"]), _k(r["reg"]), "равно" if same_score(r["kpi"]["card"], r["reg"]) else "РАСХОДИТСЯ"))
    noreg = [r["pair"] for r in rows if r.get("reg") is None]
    if noreg:
        L.append("в реестре нет записи (контроль невозможен): %s" % ", ".join(noreg))
    for p, why in refused:
        L.append("ОТКАЗ по паре %s: %s" % (p, why))
    L += ["",
          "ЧИТАТЬ ТАК. Это то же число, по которому сертифицированы чемпионы, только для набора, который реально торгует бот (статичная рука) и для расписания без подглядывания (причинная рука). Отношение руки 'card' должно равняться записанному в реестре чемпионов.",
          "ГРАНИЦА КОРПУСА: одна лента 2022-06..2026-07 на пару, пары зависимы общими событиями; зависший цикл у руки без подглядывания - событие, а не частота; просадка - тиковая по цене, без накопленного свопа за ночи (ДОЛГ T-346: на 16 карточках сдвиг пола от переноса -4.3..+12.0%, медиана -0.1%)."]
    return "\n".join(L) + "\n"


def run_report(write: bool = False, root: str = ROOT, out: str = OUT, loader=load_metrics) -> str:
    text = render(compare(PAIRS, root, loader))
    if write:
        with open(out, "w", encoding="utf-8", newline="\n") as f:
            f.write(text)
    return text


def self_test() -> int:
    import shutil
    import tempfile

    # ---- scalars / pick / kpi
    res = {"net_profit": 10.5, "trades": 7, "name": "x", "flag": True, "none": None, "curves": [1, 2, 3], "metrics": {"net_profit_liquidation": 100.0, "equity_max_drawdown": 40.0, "deep": {"a": 1, "b": [1]}}, "arr": (1, 2)}
    s = scalars(res)
    assert s["net_profit"] == 10.5 and s["trades"] == 7 and s["name"] == "x" and s["flag"] is True and s["none"] is None, s
    assert "curves" not in s and "arr" not in s and "metrics.deep.b" not in s, s
    assert s["metrics.net_profit_liquidation"] == 100.0 and "metrics.deep.a" not in s, s            # depth 2: the top level and one nested level
    assert scalars(res, depth=3)["metrics.deep.a"] == 1 and "metrics.deep.b" not in scalars(res, depth=3)
    assert "metrics.net_profit_liquidation" not in scalars(res, depth=1) and scalars(res, depth=1)["net_profit"] == 10.5
    assert pick(s, "net_profit_liquidation") == 100.0 and pick(s, "net_profit") == 10.5 and pick(s, "nothing") is None
    assert pick({"net_profit_liquidation": 5.0, "x.net_profit_liquidation": 9.0}, "net_profit_liquidation") == 5.0      # the plain name wins
    assert abs(kpi({"net_profit_liquidation": 100.0, "equity_max_drawdown": 40.0}) - 2.5) < 1e-12
    assert abs(kpi({"m.net_profit_liquidation": -30.0, "m.equity_max_drawdown": 60.0}) + 0.5) < 1e-12
    assert kpi(None) is None and kpi({}) is None and kpi({"net_profit_liquidation": 5.0}) is None and kpi({"net_profit_liquidation": 5.0, "equity_max_drawdown": 0.0}) is None
    assert kpi({"net_profit_liquidation": 5.0, "equity_max_drawdown": -1.0}) is None and kpi({"net_profit_liquidation": "x", "equity_max_drawdown": 3.0}) is None
    assert kpi({"net_profit_liquidation": 1.0, "equity_max_drawdown": 0.5}) == 2.0 and kpi({"net_profit_liquidation": 1.0, "equity_max_drawdown": 1.0}) == 1.0     # the denominator is positive, not 'above one'

    # ---- capturing: the runner remembers the result of its last call and is put back afterwards, also after an exception
    calls = []
    st = types.SimpleNamespace()
    st.run_trial = lambda *a, **k: (calls.append((a, k)) or {"net_profit_liquidation": 1.0, "equity_max_drawdown": 2.0})
    orig = st.run_trial
    store: dict = {}
    with capturing(st, store):
        assert st.run_trial is not orig
        out = st.run_trial("c", "P", ("w0", "w1"), "on", None, flags_doc=1)
    assert out == store["res"] == {"net_profit_liquidation": 1.0, "equity_max_drawdown": 2.0} and calls == [(("c", "P", ("w0", "w1"), "on", None), {"flags_doc": 1})], (store, calls)
    assert st.run_trial is orig
    try:
        with capturing(st, {}):
            raise ValueError("boom")
    except ValueError:
        pass
    assert st.run_trial is orig

    # ---- run_arm with stubs for the twin module and the schedule-shift module
    root = tempfile.mkdtemp(prefix="t581k_")
    try:
        import t581_schedule_shift as SS
        builder = types.SimpleNamespace(_TF_MINUTES={"H1": 60})
        builder.build_schedule_rows = lambda cfg, df, pip: [{"time": 7200, "long": {}, "short": {}}]
        seen = []

        def fake_card_twin(pair, out=None, schedule=None, log=print, **k):
            seen.append((pair, out, schedule))
            if st.run_trial is orig:
                raise AssertionError("the capture was not active inside the run")
            st.run_trial("cfg", pair, ("w0", "w1"), schedule)
            if getattr(fake_card_twin, "touch_builder", False):
                builder.build_schedule_rows(types.SimpleNamespace(timeframe="H1"), "df", 1.0)
            return {}
        st.run_card_twin = fake_card_twin
        results = {"card": {"net_profit_liquidation": 200.0, "equity_max_drawdown": 50.0, "trades": 9, "curves": [1], "note": "ёж"},
                   "shifted": {"net_profit_liquidation": 90.0, "equity_max_drawdown": 60.0, "trades": 8},
                   "static": {"net_profit_liquidation": -30.0, "equity_max_drawdown": 120.0, "trades": 7}}

        def fake_trial(cfg, pair, window, schedule, *a, **k):
            fake_trial.n += 1
            key = "static" if schedule == "off" else ("shifted" if fake_card_twin.touch_builder else "card")
            return dict(results[key], tick_count=1000 + fake_trial.n)
        fake_trial.n = 0
        st.run_trial = fake_trial
        orig = st.run_trial
        lines = []
        fake_card_twin.touch_builder = False
        rc = run_arm("nzdchf", "card", st, SS, builder, root, log=lines.append)
        assert seen[-1] == ("nzdchf", doc_path("nzdchf", "card", root), "on") and rc["metrics"]["_arm"] == "card" and rc["metrics"]["_schedule"] == "on" and rc["metrics"]["_pair"] == "NZDCHF", (seen, rc["metrics"])
        mm = load_metrics("NZDCHF", "card", root)
        assert mm is not None and kpi(mm) == 4.0 and "curves" not in mm and mm["trades"] == 9, mm
        raw = open(metrics_path("NZDCHF", "card", root), encoding="utf-8").read()
        assert raw.startswith("{" + chr(10) + ' "_arm": "card",' + chr(10)) and '"note": "ёж"' in raw, raw[:200]      # indent 1, keys sorted, non-ASCII kept as it is
        assert any("ratio 4.000" in x for x in lines), lines
        run_arm("nzdchf", "static", st, SS, builder, root, log=lines.append)
        assert seen[-1] == ("nzdchf", doc_path("nzdchf", "static", root), "off") and kpi(load_metrics("NZDCHF", "static", root)) == -0.25
        fake_card_twin.touch_builder = True
        used = []

        class SSStub:
            MODULE = SS.MODULE

            @staticmethod
            def patched(m, r):
                used.append(m)
                return SS.patched(m, r)
        r3 = run_arm("nzdchf", "shifted", st, SSStub, builder, root, log=lines.append)
        assert used == [builder], used          # the module handed in is the one whose builder was replaced, and the injected helper is the one used
        assert seen[-1] == ("nzdchf", doc_path("nzdchf", "shifted", root), "on") and r3["record"]["step"] == 3600 and kpi(load_metrics("NZDCHF", "shifted", root)) == 1.5, (seen, r3)
        assert load_metrics("NZDCHF", "shifted", root)["_shift_step_s"] == 3600 and "_shift_step_s" not in load_metrics("NZDCHF", "card", root)
        fake_card_twin.touch_builder = False
        try:
            run_arm("nzdchf", "shifted", st, SS, builder, root, log=lines.append)
            raise AssertionError("a shifted run whose builder was never called must be refused")
        except SystemExit as e:
            assert "подмена расписания не сработала" in str(e), e
        try:
            run_arm("nzdchf", "bogus", st, SS, builder, root, log=lines.append)
            raise AssertionError("an unknown arm must be refused")
        except SystemExit as e:
            assert "рука 'bogus' неизвестна" in str(e), e
        st.run_trial = orig        # run_trial never called inside the twin -> refused
        st.run_card_twin = lambda *a, **k: {}
        try:
            run_arm("nzdchf", "card", st, SS, builder, root, log=lines.append)
            raise AssertionError("a run that never called the trial runner must be refused")
        except SystemExit as e:
            assert "не вернул результата" in str(e), e

        # ---- batch
        cmds = batch_commands(["eurusd", "NZDUSD"], ["card", "shifted"])
        assert [(c[-3], c[-1]) for c in cmds] == [("EURUSD", "card"), ("EURUSD", "shifted"), ("NZDUSD", "card"), ("NZDUSD", "shifted")], cmds
        assert all(c[0] == sys.executable and c[4].endswith("t581_arm_kpi.py") and c[5] == "--run" and c[-4] == "--pair" and c[-2] == "--arm" for c in cmds), cmds
        assert batch_commands([], ["card"]) == [] and batch_commands(["a"], []) == []

        class Done:
            def __init__(self, rc):
                self.returncode = rc
        ran = []

        def ok(cmd, cwd=None):
            ran.append((cmd[-3], cmd[-1], cwd))
            return Done(0)
        logs = []
        assert run_batch(["eurusd"], ["card", "static"], ok, logs.append) == 0 and ran == [("EURUSD", "card", ROOT), ("EURUSD", "static", ROOT)], ran
        assert logs[0].endswith("t581_arm_kpi.py --run --pair EURUSD --arm card") and logs[-1] == "[batch] done: EURUSD x card static", logs
        ran.clear()

        def bad(cmd, cwd=None):
            ran.append((cmd[-3], cmd[-1]))
            return Done(5 if cmd[-1] == "static" else 0)
        logs = []
        assert run_batch(["eurusd", "audcad"], ["card", "static"], bad, logs.append) == 5 and ran == [("EURUSD", "card"), ("EURUSD", "static")], ran
        assert logs[-1] == "[batch] STOPPED: exit 5", logs

        # ---- compare / verdict / render on synthetic metrics with DIFFERENT numbers per arm
        def put(pair, arm, liq, dd):
            os.makedirs(arm_dir(pair, root), exist_ok=True)
            with open(metrics_path(pair, arm, root), "w", encoding="utf-8") as f:
                json.dump({"net_profit_liquidation": liq, "equity_max_drawdown": dd}, f)
        for pair, vals in {"AAA": ((300, 100), (150, 100), (60, 120)),          # 3.0, 1.5, 0.5
                           "BBB": ((100, 50), (120, 40), (-90, 30)),            # 2.0, 3.0, -3.0   (the causal arm is HIGHER than the card)
                           "CCC": ((-10, 20), (-20, 20), (-40, 20))}.items():  # -0.5, -1.0, -2.0 (the card ratio is not positive)
            for arm, (liq, dd) in zip(("card", "shifted", "static"), vals):
                put(pair, arm, liq, dd)
        put("DDD", "card", 10, 5)
        put("EEE", "card", 10, 5)
        put("EEE", "shifted", 10, 5)
        put("EEE", "static", 10, 0)                                              # zero drawdown
        res2 = compare(("AAA", "BBB", "CCC", "DDD", "EEE", "FFF"), root)
        got = {r["pair"]: r for r in res2["rows"]}
        ref = dict(res2["refused"])
        assert set(got) == {"AAA", "BBB", "CCC"} and set(ref) == {"DDD", "EEE", "FFF"}, (sorted(got), ref)
        assert "нет метрик руки: shifted, static" in ref["DDD"] and "нет числителя или знаменателя" in ref["EEE"] and "static" in ref["EEE"] and "нет метрик руки: card, shifted, static" in ref["FFF"], ref
        assert got["AAA"]["kpi"] == {"card": 3.0, "shifted": 1.5, "static": 0.5} and got["BBB"]["kpi"] == {"card": 2.0, "shifted": 3.0, "static": -3.0}, got
        v = verdict([got["AAA"], got["BBB"], got["CCC"]])
        assert v["n"] == 3 and v["shifted_lower"] == 2 and v["static_lower"] == 3, v          # AAA 1.5<3.0 yes; BBB 3.0<2.0 no; CCC -1.0<-0.5 yes | static: all three lower
        assert abs(v["median_shifted"] - statistics.median([0.5, 1.5])) < 1e-12 and abs(v["median_static"] - statistics.median([1.0 / 6.0, -1.5])) < 1e-12, v   # only the pairs with a positive card ratio: AAA, BBB
        assert verdict([])["median_shifted"] is None and verdict([])["n"] == 0
        # the boundary of 'positive card ratio': a zero ratio is excluded from the medians, a ratio between 0 and 1 is included
        zero = {"pair": "ZZZ", "m": {}, "kpi": {"card": 0.0, "shifted": 1.0, "static": 1.0}}
        assert verdict([zero])["median_shifted"] is None
        half = {"pair": "HHH", "m": {}, "kpi": {"card": 0.5, "shifted": 1.0, "static": 0.25}}
        vh = verdict([half])
        assert abs(vh["median_shifted"] - 2.0) < 1e-12 and abs(vh["median_static"] - 0.5) < 1e-12, vh
        # a tie is not 'lower'
        tie = {"pair": "TTT", "m": {}, "kpi": {"card": 2.0, "shifted": 2.0, "static": 2.0}}
        assert verdict([tie])["shifted_lower"] == 0 and verdict([tie])["static_lower"] == 0
        # number helpers
        assert _n(None) == "-" and _n(-34510.4) == "-34 510" and _n(21483.0) == "21 483" and _n(12.0) == "12" and _k(None) == "-" and _k(3.14159) == "3.14"
        put("ZERO", "card", 0, 10)
        put("ZERO", "shifted", 5, 10)
        put("ZERO", "static", -5, 10)
        put("LOW", "card", 5, 10)           # a card ratio of 0.5: between 0 and 1
        put("LOW", "shifted", 8, 10)
        put("LOW", "static", 1, 10)
        res3 = compare(("AAA", "ZERO", "LOW"), root)
        t3 = render(res3, when="01.01.2026 00:00")
        cells = {}
        for ln in t3.split(chr(10)):
            parts = [x.strip() for x in ln.split("|")]
            if len(parts) == 6 and parts[0] in ("AAA", "ZERO", "LOW"):
                cells[parts[0]] = ([x.split() for x in parts[1:4]], parts[4], parts[5])
        assert cells["AAA"] == ([["300", "100", "3.00"], ["150", "100", "1.50"], ["60", "120", "0.50"]], "x0.50", "x0.17"), cells["AAA"]
        assert cells["ZERO"] == ([["0", "10", "0.00"], ["5", "10", "0.50"], ["-5", "10", "-0.50"]], "-", "-"), cells["ZERO"]
        assert cells["LOW"] == ([["5", "10", "0.50"], ["8", "10", "0.80"], ["1", "10", "0.10"]], "x1.60", "x0.20"), cells["LOW"]
        text = render(res2, when="01.01.2026 00:00")
        assert "ОТКАЗ по паре DDD" in text and "ОТКАЗ по паре FFF" in text and "01.01.2026 00:00" in text.split("\n")[1] and "nan" not in text.lower(), text[:500]
        assert "парные счёты (3 пар): отношение причинной руки ниже карточного на 2 парах, статичной - на 3 парах; медиана причинная к карточной x1.00" in text, text
        assert "x0.50" in text and "x0.17" in text and "x1.50" in text and "x-1.50" in text and "статичная к карточной x-0.67" in text, text
        tx = render({"rows": [], "refused": []}, when="x")
        assert "парные счёты" not in tx and "ЧИТАТЬ ТАК" in tx
        # ---- the registered score: the champion's certified ratio, the control of the card arm
        reg_file = os.path.join(root, "champions.json")
        with open(reg_file, "w", encoding="utf-8") as f:
            json.dump([{"symbol": "AAA", "score": 3.0004}, {"symbol": "bbb", "score": "x"}, {"symbol": "CCC", "score": True}, "junk", {"symbol": "DDD", "score": -0.5}], f)
        assert registered_score("aaa", reg_file) == 3.0004 and registered_score("AAA", reg_file) == 3.0004 and registered_score("DDD", reg_file) == -0.5
        assert registered_score("BBB", reg_file) is None and registered_score("CCC", reg_file) is None and registered_score("ZZZ", reg_file) is None      # a text or boolean score, a missing pair
        assert registered_score("AAA", os.path.join(root, "nope.json")) is None
        with open(reg_file, "w", encoding="utf-8") as f:
            f.write("not json")
        assert registered_score("AAA", reg_file) is None
        with open(reg_file, "w", encoding="utf-8") as f:
            json.dump({"AAA": 3.0}, f)
        assert registered_score("AAA", reg_file) is None                                                         # a dict, not a list of entries
        assert os.path.basename(REGISTRY) == "champions.json" and CONTROL_TOL == 1e-3
        # same_score: within 0.1% of the registered one, both signs
        assert same_score(3.0, 3.0) and same_score(3.0029, 3.0) and not same_score(3.0031, 3.0) and same_score(2.9971, 3.0) and not same_score(2.9969, 3.0)
        assert same_score(0.0, 0.0) and not same_score(0.001, 0.0)                                                   # a registered zero: equal only to zero
        assert same_score(-0.4996, -0.5) and not same_score(-0.4994, -0.5) and same_score(-0.5004, -0.5) and not same_score(-0.5006, -0.5)
        regs = {"AAA": 3.0, "BBB": 9.0, "CCC": None}
        res4 = compare(("AAA", "BBB", "CCC"), root, registry=lambda p: regs[p])
        r4 = {r["pair"]: r for r in res4["rows"]}
        assert r4["AAA"]["reg"] == 3.0 and r4["BBB"]["reg"] == 9.0 and r4["CCC"]["reg"] is None, r4
        v4 = verdict(res4["rows"])
        assert v4["control_n"] == 2 and v4["control_ok"] == 1, v4                                              # AAA: card 3.0 equals 3.0; BBB: card 2.0 against 9.0
        t4 = render(res4, when="x")
        assert "КОНТРОЛЬ: рука card против записанного балла реестра чемпионов (допуск 0.1%): равно на 1 парах из 2" in t4, t4
        assert "   AAA      рука 3.00, реестр 3.00, равно" in t4 and "   BBB      рука 2.00, реестр 9.00, РАСХОДИТСЯ" in t4, t4
        assert "в реестре нет записи (контроль невозможен): CCC" in t4, t4
        t5 = render(compare(("AAA",), root, registry=lambda p: None), when="x")
        assert "КОНТРОЛЬ" not in t5 and "в реестре нет записи (контроль невозможен): AAA" in t5, t5
        t6 = render(compare(("AAA",), root, registry=lambda p: 3.0), when="x")
        assert "КОНТРОЛЬ" in t6 and "в реестре нет записи" not in t6, t6
        assert verdict([tie])["control_n"] == 0 and verdict([tie])["control_ok"] == 0                          # rows of older callers carry no 'reg'
        real_rs = globals()["registered_score"]
        globals()["registered_score"] = lambda p, *a: {"AAA": 1.5}.get(p)
        try:
            assert compare(("AAA", "BBB"), root)["rows"][0]["reg"] == 1.5 and compare(("AAA", "BBB"), root)["rows"][1]["reg"] is None      # the default registry is registered_score
        finally:
            globals()["registered_score"] = real_rs
        # report writing: default does not write, --write does
        o1, o2 = os.path.join(root, "rep1.txt"), os.path.join(root, "rep2.txt")
        t1 = run_report(True, root, o1)
        assert os.path.exists(o1) and open(o1, encoding="utf-8").read() == t1 and "ОТКАЗ по паре AUDCAD" in t1
        run_report(root=root, out=o2)
        assert not os.path.exists(o2), "run_report wrote a file although write was not asked"
        # the command line
        saved_argv, saved = sys.argv, (globals()["run_arm"], globals()["run_batch"])
        got_calls = []
        try:
            globals()["run_arm"] = lambda p, a, *x, **k: got_calls.append((p, a))
            globals()["run_batch"] = lambda pairs, arms, *x, **k: got_calls.append((tuple(pairs), tuple(arms))) or 9
            sys.argv = ["x", "--run"]
            try:
                main()
                raise AssertionError("--run without --pair/--arm must be refused")
            except SystemExit as e:
                assert "--run требует --pair и --arm" in str(e) and not got_calls, (e, got_calls)
            for argv in (["x", "--run", "--pair", "nzdchf"], ["x", "--run", "--arm", "card"]):
                sys.argv = argv
                try:
                    main()
                    raise AssertionError("--run needs both --pair and --arm: %r" % argv)
                except SystemExit as e:
                    assert "--run требует --pair и --arm" in str(e) and not got_calls, (e, got_calls)
            sys.argv = ["x", "--run", "--pair", "FOO", "--arm", "card"]
            try:
                main()
                raise AssertionError("an unknown pair must be refused")
            except SystemExit as e:
                assert "не из списка" in str(e) and not got_calls, (e, got_calls)
            sys.argv = ["x", "--run", "--pair", "nzdchf", "--arm", "static"]
            assert main() == 0 and got_calls == [("NZDCHF", "static")], got_calls
            sys.argv = ["x", "--batch", "--pairs", "eurusd,NZDUSD", "--arms", "card,shifted"]
            assert main() == 9 and got_calls[-1] == (("eurusd", "NZDUSD"), ("card", "shifted")), got_calls
            sys.argv = ["x", "--batch", "--pairs", "eurusd,BAD", "--arms", "card"]
            try:
                main()
                raise AssertionError("an unknown pair in the batch must be refused")
            except SystemExit as e:
                assert "не из списка" in str(e), e
            sys.argv = ["x", "--batch", "--pairs", "eurusd", "--arms", "card,nope"]
            try:
                main()
                raise AssertionError("an unknown arm in the batch must be refused")
            except SystemExit as e:
                assert "неизвестна" in str(e), e
        finally:
            sys.argv = saved_argv
            globals()["run_arm"], globals()["run_batch"] = saved
    finally:
        shutil.rmtree(root, ignore_errors=True)
    print("t581_arm_kpi self-test: OK")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--run", action="store_true", help="one arm of one pair (--pair, --arm)")
    ap.add_argument("--batch", action="store_true", help="each (pair, arm) in its own process, one at a time (--pairs, --arms)")
    ap.add_argument("--pair", default="")
    ap.add_argument("--arm", default="")
    ap.add_argument("--pairs", default="")
    ap.add_argument("--arms", default=",".join(ARMS))
    ap.add_argument("--report", action="store_true")
    ap.add_argument("--write", action="store_true", help="with --report: write docs/reports/T581_arm_kpi.txt")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args()
    if a.self_test:
        return self_test()
    sys.stdout.reconfigure(encoding="utf-8")
    if a.run:
        if not a.pair or not a.arm:
            raise SystemExit("ОТКАЗ: --run требует --pair и --arm")
        if a.pair.upper() not in PAIRS:
            raise SystemExit("ОТКАЗ: пара %s не из списка T-556 %s" % (a.pair, ", ".join(PAIRS)))
        run_arm(a.pair.upper(), a.arm)
        return 0
    if a.batch:
        pairs = [p for p in a.pairs.split(",") if p]
        arms = [x for x in a.arms.split(",") if x]
        if not pairs:
            raise SystemExit("ОТКАЗ: --batch требует --pairs")
        for p in pairs:
            if p.upper() not in PAIRS:
                raise SystemExit("ОТКАЗ: пара %s не из списка T-556 %s" % (p, ", ".join(PAIRS)))
        for x in arms:
            if x not in ARMS:
                raise SystemExit("ОТКАЗ: рука %r неизвестна, есть %s" % (x, ", ".join(ARMS)))
        return run_batch(pairs, arms)
    if a.report:
        print(run_report(write=a.write))
        return 0
    ap.print_help()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
