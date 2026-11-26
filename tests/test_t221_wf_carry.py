# -*- coding: utf-8 -*-
"""T-221 п.2-3: CARRY-OVER в walk-forward - нога фолда N+1 стартует с открытых
корзин ТОГО ЖЕ конфига на конце фолда N, а не с плоского счёта.

Что здесь проверяется, в порядке, в котором оно может сломаться:

(a) ПЛАНИРОВЩИК ЦЕПИ (_carry_plan/_carry_leg). Правило наследования - «тот же
    param_hash отобран и в предыдущем фолде, и в этом, и окна OOS смыкаются»;
    всё остальное стартует плоским. Топ-K отбирается ЗАНОВО на каждом фолде,
    поэтому цепь есть у КОНФИГА, а не у места в топе и не у run_id.

(b) ГРАЦИЯ 0 НА ЦЕПИ. Воркер выгружает состояние на конце ПОДАННОЙ ленты: при
    грации 21 фолд N+1 унаследовал бы корзины трёхнедельной давности от своей
    границы, и эти три недели посчитались бы дважды.

(c) ЦЕПЬ == НЕПРЕРЫВНЫЙ ПРОГОН на синтетической ленте, по путям, которые выдал
    планировщик (гармония tests/test_t221_carry_over.py, только теперь через
    файлы цепи walk_forward, а не через переменную в памяти).

(d) --dry-run печатает ноги и НЕ считает ничего.

(e) СТРОКА ОТЧЁТА несёт ОБЕ КРАЙНОСТИ СРЕЗА (T-213) и унаследованные лоты.
"""
import json
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import walk_forward as wf                                   # noqa: E402

OUT = os.path.join("run_catalog", "X_CARRY")


def _fold(key, oos_from, oos_to, hashes):
    return {"key": key, "oos": [oos_from, oos_to],
            "legs": [{"run_id": "r%s%d" % (key[4:], j), "cfg_hash": h}
                     for j, h in enumerate(hashes)]}


def _by_hash(fold):
    return {leg["cfg_hash"]: leg for leg in fold["legs"]}


# --- (a) планировщик цепи --------------------------------------------------

def test_chain_inherits_only_the_config_selected_in_the_previous_fold():
    plan = wf._carry_plan([
        _fold("fold0", "2024-01-01", "2024-04-01", ["AAA", "BBB"]),
        _fold("fold1", "2024-04-01", "2024-07-01", ["AAA", "CCC"]),
        _fold("fold2", "2024-07-01", "2024-10-01", ["BBB", "CCC"]),
    ], OUT)

    f0, f1, f2 = (_by_hash(f) for f in plan)
    # фолд 0: наследовать не от кого, но выгрузка есть у каждой ноги
    for h, leg in f0.items():
        assert leg["initial_state"] is None
        assert "первый фолд" in leg["flat_reason"]
        assert leg["export_final_state"] == os.path.join(OUT, "carry", h, "fold0.json")
    # фолд 1: AAA наследует ИМЕННО файл фолда 0, CCC - новый конфиг, плоский
    assert f1["AAA"]["initial_state"] == os.path.join(OUT, "carry", "AAA", "fold0.json")
    assert f1["AAA"]["inherits_from"] == 0
    assert f1["CCC"]["initial_state"] is None
    assert "не отбирался" in f1["CCC"]["flat_reason"]
    # фолд 2: BBB был в фолде 0, но НЕ в фолде 1 - цепь прервалась, старт плоский
    assert f2["BBB"]["initial_state"] is None
    assert f2["CCC"]["initial_state"] == os.path.join(OUT, "carry", "CCC", "fold1.json")
    assert f2["CCC"]["inherits_from"] == 1
    # выгрузка у каждой ноги своя, по хешу и номеру фолда
    assert f2["CCC"]["export_final_state"] == os.path.join(OUT, "carry", "CCC", "fold2.json")


def test_a_gap_between_oos_windows_breaks_the_chain():
    plan = wf._carry_plan([
        _fold("fold0", "2024-01-01", "2024-04-01", ["AAA"]),
        _fold("fold1", "2024-05-01", "2024-08-01", ["AAA"]),   # дыра в месяц
    ], OUT)
    leg = _by_hash(plan[1])["AAA"]
    assert leg["initial_state"] is None
    assert "не смыкаются" in leg["flat_reason"]
    assert plan[1]["contiguous"] is False


def test_a_skipped_fold_keeps_its_own_number_in_the_state_path():
    """Пересчёт пропускает недоведённые фолды базы: файл состояния обязан
    называться номером СВОЕГО фолда, иначе имя врёт о том, чей это срез."""
    plan = wf._carry_plan([
        _fold("fold3", "2024-01-01", "2024-04-01", ["AAA"]),
        _fold("fold4", "2024-04-01", "2024-07-01", ["AAA"]),
    ], OUT)
    assert _by_hash(plan[0])["AAA"]["export_final_state"].endswith("fold3.json")
    assert _by_hash(plan[1])["AAA"]["initial_state"].endswith("fold3.json")
    assert _by_hash(plan[1])["AAA"]["inherits_from"] == 3


def test_a_duplicated_config_in_one_top_does_not_get_two_writers():
    plan = wf._carry_plan([_fold("fold0", "2024-01-01", "2024-04-01",
                                 ["AAA", "AAA"])], OUT)
    legs = plan[0]["legs"]
    assert legs[0]["export_final_state"].endswith(os.path.join("AAA", "fold0.json"))
    assert legs[1]["export_final_state"] is None
    assert "дубль" in legs[1]["flat_reason"]


# --- фальшивая готовая кампания для драйвера пересчёта ----------------------

def _fake_campaign(tmp_path, monkeypatch, selection, name="FAKE_WF"):
    """Готовый walk-forward на диске: wf_state.json + карточки фолдов.

    selection: список фолдов, в каждом - список param_hash отобранного топа.
    Геометрия берётся у самого _folds, чтобы сверка воспроизводимости в
    _plan_from_campaign проходила так же, как на настоящей кампании.
    """
    from datetime import datetime
    from dateutil.relativedelta import relativedelta
    monkeypatch.setattr(wf, "ROOT", str(tmp_path))
    d_from = datetime(2022, 6, 1)
    is_m, oos_m = 18, 3
    d_to = d_from + relativedelta(months=is_m + oos_m * len(selection))
    windows = wf._folds(d_from, d_to, is_m, oos_m)[:len(selection)]
    base = os.path.join(str(tmp_path), "run_catalog", name)
    folds = {}
    for i, hashes in enumerate(selection):
        cat = os.path.join(base, f"fold{i}_IS")
        os.makedirs(cat, exist_ok=True)
        top = []
        for j, h in enumerate(hashes):
            rid = "r%d%d" % (i, j)
            card = {"run_id": rid, "symbol": "EURUSD", "param_hash": h,
                    "config": {"symbol": "EURUSD", "marker": h}}
            with open(os.path.join(cat, f"EURUSD_NA_NA_NA_BS_{rid}.json"), "w",
                      encoding="utf-8") as fh:
                json.dump(card, fh)
            top.append({"run_id": rid, "is_recf": 2.0 - 0.1 * j})
        is_s, is_e, oos_e = windows[i]
        folds[f"fold{i}"] = {
            "is": [is_s.strftime("%Y-%m-%d"), is_e.strftime("%Y-%m-%d")],
            "oos": [is_e.strftime("%Y-%m-%d"), oos_e.strftime("%Y-%m-%d")],
            "catalog": cat, "phase": "done", "is_top": top,
            "oos_rows": [{"run_id": t["run_id"], "oos_net_liq": 1.0, "error": None}
                         for t in top]}
    os.makedirs(base, exist_ok=True)
    with open(os.path.join(base, "wf_state.json"), "w", encoding="utf-8") as fh:
        json.dump({"folds": folds, "direction": "both"}, fh)
    return base


def _fake_row(job, lots=0.0):
    (rid, _cfg, _sym, _f, _t, _kop, _curves, _dep, _dir,
     init, exp, _grace) = job
    row = {"run_id": rid, "oos_recf": 1.0, "oos_net": 100.0,
           "oos_net_liq": 80.0, "oos_closed": 100.0, "oos_terminal": -20.0,
           "oos_open_age_days": 40, "oos_trades": 7, "oos_pit": 0.0,
           "error": None, "carry_in": ({"long": {"orders": 3, "pendings": 1,
                                                 "lots": lots}} if init else None),
           "carry_out": {"long": {"orders": 2, "pendings": 0, "lots": 0.05}},
           "carry_in_lots": lots if init else 0.0,
           "carry_in_orders": 3 if init else 0,
           "carry_from": init}
    if exp:                      # цепь живёт файлами: следующий фолд их ищет
        os.makedirs(os.path.dirname(exp), exist_ok=True)
        with open(exp, "w", encoding="utf-8") as fh:
            json.dump({"__basket_state__": 1, "sides": {}, "meta": {}}, fh)
    return row


# --- (a)+(b)+(d) драйвер пересчёта -----------------------------------------

def test_recompute_builds_a_sequential_chain_with_grace_zero(tmp_path, monkeypatch,
                                                             capsys):
    _fake_campaign(tmp_path, monkeypatch, [["AAA", "BBB"], ["AAA", "CCC"]])
    seen = []

    def fake_pool(jobs, workers, key):
        seen.append((key, list(jobs)))
        return [_fake_row(j, lots=0.42) for j in jobs]

    monkeypatch.setattr(wf, "_pool_map", fake_pool)
    monkeypatch.setattr(sys, "argv", ["walk_forward.py", "--from-campaign", "FAKE_WF",
                                      "--recompute-oos", "--carry-over"])
    assert wf.main() == 0

    # фолды идут ПО ПОРЯДКУ: фолд 1 читает файл, который записал фолд 0
    assert [k for k, _ in seen] == ["fold0", "fold1"]
    j0 = {j[0]: j for j in seen[0][1]}
    j1 = {j[0]: j for j in seen[1][1]}
    assert all(j[11] == 0 for j in list(j0.values()) + list(j1.values())), \
        "грация на цепи обязана быть 0 - иначе выгрузка снята за хвостом грации"
    assert wf.CARRY_GRACE_DAYS == 0
    # r00 = AAA фолда 0: стартует плоским и выгружает своё состояние
    assert j0["r00"][9] is None and j0["r00"][10].endswith(os.path.join("AAA", "fold0.json"))
    # r10 = AAA фолда 1: наследует ИМЕННО файл фолда 0
    assert j1["r10"][9] == j0["r00"][10]
    # r11 = CCC, новый конфиг - плоский старт
    assert j1["r11"][9] is None
    # BBB фолда 0 выгрузился, но в фолде 1 не отобран - его файл никто не читает
    assert j0["r01"][10].endswith(os.path.join("BBB", "fold0.json"))
    assert all(j[9] != j0["r01"][10] for j in j1.values())

    # состояние прогона и отчёт легли в каталог-побратим, база не тронута
    out = os.path.join(str(tmp_path), "run_catalog", "FAKE_WF_CARRY")
    assert os.path.exists(os.path.join(out, "wf_state.json"))
    assert os.path.exists(os.path.join(out, "carry_report.txt"))
    with open(os.path.join(str(tmp_path), "run_catalog", "FAKE_WF", "wf_state.json"),
              encoding="utf-8") as fh:
        base_state = json.load(fh)
    assert base_state["folds"]["fold0"]["oos_rows"][0]["oos_net_liq"] == 1.0
    txt = capsys.readouterr().out
    assert "ликвид." in txt and "закрытый" in txt


def test_recompute_without_carry_over_starts_every_leg_flat(tmp_path, monkeypatch):
    _fake_campaign(tmp_path, monkeypatch, [["AAA"], ["AAA"]])
    seen = []
    monkeypatch.setattr(wf, "_pool_map",
                        lambda jobs, workers, key: (seen.extend(jobs),
                                                    [_fake_row(j) for j in jobs])[1])
    monkeypatch.setattr(sys, "argv", ["walk_forward.py", "--from-campaign", "FAKE_WF",
                                      "--recompute-oos"])
    assert wf.main() == 0
    assert all(j[9] is None and j[10] is None for j in seen)
    assert all(j[11] == 21 for j in seen), \
        "контрольная рука обязана считаться как база - грация 21"


def test_dry_run_lists_the_legs_and_runs_nothing(tmp_path, monkeypatch, capsys):
    _fake_campaign(tmp_path, monkeypatch, [["AAA", "BBB"], ["AAA", "CCC"]])

    def boom(*a, **k):
        raise AssertionError("--dry-run посчитал ногу - это уже не сухой прогон")

    monkeypatch.setattr(wf, "_pool_map", boom)
    monkeypatch.setattr(wf, "_oos_leg", boom)
    monkeypatch.setattr(sys, "argv", ["walk_forward.py", "--from-campaign", "FAKE_WF",
                                      "--recompute-oos", "--carry-over", "--dry-run"])
    assert wf.main() == 0
    out = capsys.readouterr().out
    assert "ног всего 4: наследуют 1, стартуют плоскими 3" in out
    assert "НИЧЕГО НЕ ЗАПУЩЕНО" in out
    assert not os.path.exists(os.path.join(str(tmp_path), "run_catalog", "FAKE_WF_CARRY"))


def test_the_live_driver_chains_folds_and_writes_the_report(tmp_path, monkeypatch):
    """Тот же путь, но в ЖИВОМ walk-forward (не в пересчёте): кампании фолдов
    подделаны, а ноги OOS строятся настоящим кодом фазы oos. Проверяется то,
    ради чего задача и заведена: фолд 1 получает файл фолда 0 для конфига,
    отобранного дважды, и не получает ничего для нового."""
    out = str(tmp_path / "run_catalog" / "LIVE_WF")
    # карточки «кампаний» фолдов: fold0 отбирает AAA и BBB, fold1 - AAA и CCC
    picks = {0: [("r00", "AAA"), ("r01", "BBB")], 1: [("r10", "AAA"), ("r11", "CCC")]}
    for i, legs in picks.items():
        cat = os.path.join(out, f"fold{i}_IS")
        os.makedirs(cat, exist_ok=True)
        for rid, h in legs:
            with open(os.path.join(cat, f"EURUSD_NA_NA_NA_BS_{rid}.json"), "w",
                      encoding="utf-8") as fh:
                json.dump({"run_id": rid, "symbol": "EURUSD", "param_hash": h,
                           "config": {"symbol": "EURUSD", "marker": h}}, fh)

    import scripts.launch_guard as lg
    monkeypatch.setattr(lg, "guard_or_exit", lambda *a, **k: None)
    monkeypatch.setattr(wf, "_enqueue_campaign", lambda *a, **k: "tid")
    monkeypatch.setattr(wf, "_ticket_state", lambda tid: "done")
    monkeypatch.setattr(wf, "_top_runs", lambda cat, k, by=None: [
        (rid, 2.0 - 0.1 * j)
        for j, (rid, _h) in enumerate(picks[int(os.path.basename(cat)[4:-3])])])
    seen = []

    def fake_pool(jobs, workers, key):
        seen.append((key, list(jobs)))
        return [_fake_row(j, lots=0.11) for j in jobs]

    monkeypatch.setattr(wf, "_pool_map", fake_pool)
    monkeypatch.setattr(sys, "argv", ["walk_forward.py", "EURUSD", "2022-06-01",
                                      "2023-09-01", "--out-dir", out, "--carry-over",
                                      "--is-months", "9", "--oos-months", "3",
                                      "--top", "2"])
    assert wf.main() == 0

    assert [k for k, _ in seen] == ["fold0", "fold1"], "фолды обязаны идти по порядку"
    j0 = {j[0]: j for j in seen[0][1]}
    j1 = {j[0]: j for j in seen[1][1]}
    assert all(j[11] == 0 for j in list(j0.values()) + list(j1.values()))
    assert j0["r00"][9] is None
    assert j1["r10"][9] == j0["r00"][10] == os.path.join(out, "carry", "AAA", "fold0.json")
    assert j1["r11"][9] is None, "новый в топе конфиг обязан стартовать плоским"
    with open(os.path.join(out, "carry_report.txt"), encoding="utf-8") as fh:
        rep = fh.read()
    assert "НАСЛЕДОВАНИЕ:" in rep and "нас.лоты" in rep
    with open(os.path.join(out, "wf_state.json"), encoding="utf-8") as fh:
        st = json.load(fh)
    assert st["carry_over"] is True
    assert st["folds"]["fold1"]["carry"][0]["inherits_from"] == 0


def test_recompute_demands_a_finished_campaign(monkeypatch):
    monkeypatch.setattr(sys, "argv", ["walk_forward.py", "--recompute-oos"])
    with pytest.raises(SystemExit):
        wf.main()


# --- (b) грация и пути доезжают до самого воркера ---------------------------

def test_the_leg_passes_grace_and_both_state_paths_to_the_worker(tmp_path, monkeypatch):
    seen = {}

    def fake_trial(cfg, symbol, d_from, d_to, **kw):
        seen.update(kw)
        return {"metrics": {"net_profit": 10.0, "net_profit_liquidation": 4.0,
                            "equity_recovery_factor": 1.0, "trades": 3,
                            "deposit": 10000.0},
                "cycles": [], "carry_over": {
                    "inherited": {"long": {"orders": 2, "pendings": 0, "lots": 0.03}},
                    "exported": {"long": {"orders": 1, "pendings": 0, "lots": 0.01}}}}

    import python_bridge.loadtest.supervisor_worker as sw
    monkeypatch.setattr(sw, "run_one_trial", fake_trial)
    exp = os.path.join(str(tmp_path), "carry", "AAA", "fold1.json")
    row = wf._oos_leg(("rid", {"symbol": "EURUSD"}, "EURUSD", "2024-04-01",
                       "2024-07-01", True, None, 10000.0, "both",
                       "prev.json", exp, wf.CARRY_GRACE_DAYS))
    assert seen["grace_period_days"] == 0
    assert seen["initial_state_path"] == "prev.json"
    assert seen["export_final_state_path"] == exp
    assert os.path.isdir(os.path.dirname(exp)), "каталог под выгрузку не создан"
    assert row["oos_net"] == 10.0 and row["oos_net_liq"] == 4.0
    assert row["carry_in_lots"] == 0.03 and row["carry_in_orders"] == 2


def test_an_old_short_job_tuple_still_means_the_old_behaviour(monkeypatch):
    """Хвост кортежа терпим к версии родителя (авария 2026-08-11): старый
    родитель шлёт 8 или 9 полей, и это обязано значить «без наследования,
    грация 21», а не падение дочернего процесса."""
    seen = {}

    def fake_trial(cfg, symbol, d_from, d_to, **kw):
        seen.update(kw)
        return {"metrics": {"net_profit": 1.0, "trades": 1}, "cycles": []}

    import python_bridge.loadtest.supervisor_worker as sw
    monkeypatch.setattr(sw, "run_one_trial", fake_trial)
    row = wf._oos_leg(("rid", {}, "EURUSD", "2024-04-01", "2024-07-01", True,
                       None, 10000.0))
    assert seen["grace_period_days"] == 21
    assert seen["initial_state_path"] is None
    assert seen["export_final_state_path"] is None
    assert seen["direction"] == "both"
    assert "carry_in" not in row


# --- (c) цепь == непрерывный прогон ----------------------------------------

def test_the_planned_chain_reproduces_the_continuous_run(tmp_path):
    """Ленту, движки и отпечаток корзины берём у теста п.1 - здесь проверяется
    ровно то, что добавил п.2: ПУТИ ЦЕПИ. Состояние едет фолд->фолд через файл,
    который назвал планировщик, и склейка обязана дать непрерывный прогон."""
    from python_bridge.engine.basket_state import (apply_side_state,
                                                   export_run_state, read_state,
                                                   write_state)
    from python_bridge.engine.tick_core_fast import VectorizedTickGridEngine
    t221 = pytest.importorskip("test_t221_carry_over")

    tape = t221._hang_tape()
    split = t221.SPLIT
    out = str(tmp_path / "run_catalog" / "MINI_CARRY")
    plan = wf._carry_plan([
        _fold("fold0", "2024-01-01", "2024-04-01", ["AAA"]),
        _fold("fold1", "2024-04-01", "2024-07-01", ["AAA"]),
    ], out)
    leg0 = plan[0]["legs"][0]
    leg1 = plan[1]["legs"][0]
    assert leg1["initial_state"] == leg0["export_final_state"]

    cont = t221._engine(True, cls=VectorizedTickGridEngine)
    cont_cycles = cont.run(tape)

    first = t221._engine(True, cls=VectorizedTickGridEngine)
    first_cycles = first.run(tape.iloc[:split])
    assert first.orders, "на границе фолда корзина пуста - цепь ничего не проверяет"
    os.makedirs(os.path.dirname(leg0["export_final_state"]), exist_ok=True)
    write_state(leg0["export_final_state"],
                export_run_state({"long": first}, meta={"symbol": "EURUSD"}))

    second = t221._engine(True, cls=VectorizedTickGridEngine)
    apply_side_state(second, read_state(leg1["initial_state"])["sides"]["long"])
    second_cycles = second.run(tape.iloc[split:], resume=True)

    assert t221._closed(first_cycles) + t221._closed(second_cycles) == \
        t221._closed(cont_cycles)
    assert t221._open_snap(second_cycles) == t221._open_snap(cont_cycles)
    assert t221._basket_fingerprint(second) == t221._basket_fingerprint(cont)
    # ДЕНЬГИ: закрытый доход цепи складывается в закрытый доход непрерывного
    def closed_sum(cycles):
        return round(sum(c.profit for c in cycles if c.closed), 6)
    assert round(closed_sum(first_cycles) + closed_sum(second_cycles), 6) == \
        closed_sum(cont_cycles)


# --- (e) строка отчёта -----------------------------------------------------

_BAD_GLYPHS = "−×≈≤≥±"


def _row(**kw):
    r = {"run_id": "abc12345", "oos_net": 231.16, "oos_net_liq": -2653.0,
         "oos_closed": 900.5, "oos_terminal": -3553.5, "oos_open_age_days": 212,
         "oos_trades": 125, "carry_in": {"long": {"orders": 4, "pendings": 2,
                                                  "lots": 0.42}},
         "carry_in_lots": 0.42, "carry_in_orders": 4, "error": None}
    r.update(kw)
    return r


def test_the_leg_line_prints_both_extremes_and_the_inherited_lots():
    line = wf._leg_line("fold3", _row())
    assert "ликвид. -2653.00" in line
    assert "закрытый 900.50" in line
    assert "обе крайности среза" in line
    assert "терминал -3553.50" in line
    assert "возраст открытой 212 дн" in line
    assert "унаследовано на старте: long 0.42 лота / 4 орд." in line
    assert not any(g in line for g in _BAD_GLYPHS)


def test_a_flat_leg_says_so_instead_of_hiding_the_zero():
    line = wf._leg_line("fold0", _row(carry_in=None, carry_in_lots=0.0,
                                      carry_in_orders=0))
    assert "плоский старт" in line


def test_the_report_table_carries_the_burden_column_and_the_rule():
    state = {"folds": {"fold0": {"oos": ["2024-01-01", "2024-04-01"],
                                 "carry": [{"run_id": "abc12345",
                                            "cfg_hash": "AAA",
                                            "inherits_from": None}],
                                 "oos_rows": [_row(carry_in=None, carry_in_lots=0.0,
                                                   carry_in_orders=0)]},
                       "fold1": {"oos": ["2024-04-01", "2024-07-01"],
                                 "carry": [{"run_id": "abc12345",
                                            "cfg_hash": "AAA",
                                            "inherits_from": 0}],
                                 "oos_rows": [_row()]}}}
    txt = wf._carry_report(state, "T-221 проверка")
    assert "ликвид." in txt and "закрытый" in txt and "терминал" in txt
    assert "нас.лоты" in txt and "нас.орд" in txt
    assert "плоский" in txt and "фолд0" in txt
    assert "НАСЛЕДОВАНИЕ:" in txt and "param_hash" in txt
    assert "обе крайности среза" in txt
    # T-505 (rv-tests-5 A1): fold1 inherits fold0's basket, so fold0's terminal
    # -3553.50 is NOT liquidated a second time. Chain liquidation = closed
    # 900.50 + 900.50 + terminal of the LAST fold -3553.50 = -1752.50 (the old
    # per-fold sum of oos_net_liq, -2653.00 x 2 = -5306.00, counted it twice).
    assert "ИТОГО по 2 ногам: ликвидация -1752.50, закрытый 1801.00" in txt
    assert "терминалы НЕунаследованных ног -3553.50" in txt
    assert not any(g in txt for g in _BAD_GLYPHS)
