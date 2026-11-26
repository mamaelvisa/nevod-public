# -*- coding: utf-8 -*-
"""T-215 п.3 (профиль «реальные деньги»): пад считается, мёртвая книга
пропускается с причиной, руки различаются ровно в двух местах (пад в конфиге,
плечо во флагах), каталог возобновляем по ключу, а сводка считает паспорта.

ЗАЧЕМ КАЖДЫЙ. Пад - это арифметика, которую легко написать «BrokerA минус
лента» и молча получить отрицательный стресс на символе с широкой лентой.
Мёртвая книга - три символа, для которых пад был бы выдуманным числом.
Руки - тот самый класс отказа, который ловит правило мини-прогона: рука,
неотличимая от контроля, возвращает копию базы и выглядит как результат.
Возобновляемость - каталог с уже посчитанной рукой не должен платить за
удалённый преflight. Сводка - число, ради которого исследование затевалось.
"""
import importlib.util
import io
import json
import os
import sys

import pytest

pytestmark = pytest.mark.guard

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS = os.path.join(ROOT, "scripts")
sys.path.insert(0, SCRIPTS)


def _mod():
    spec = importlib.util.spec_from_file_location("t215_realmoney_t",
                                                  os.path.join(SCRIPTS, "t215_realmoney.py"))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


# --- пад -----------------------------------------------------------------

def test_pad_is_the_difference_plus_slippage():
    m = _mod()
    assert m.pad_pips(1.4, 1.0) == 0.7          # 0.4 разницы + 0.3 слиппеджа
    assert m.pad_pips(2.2, 0.6) == 1.9
    assert m.pad_pips(4.6, 0.7) == 4.2


def test_tape_wider_than_alfa_still_pays_the_slippage():
    """Лента шире Альфы - это НЕ скидка: стресс спреда уже в базе, добавить
    остаётся слиппедж, которого у движка нет вовсе (T-155)."""
    m = _mod()
    assert m.pad_pips(1.4, 2.0) == 0.3
    assert m.pad_pips(1.4, 9.9) == 0.3
    assert m.pad_pips(1.4, 1.4) == 0.3


def test_slippage_floor_is_the_t155_number():
    m = _mod()
    assert m.SLIPPAGE_PIPS == 0.3


# --- мёртвая книга -------------------------------------------------------

def test_dead_book_symbols_are_skipped_with_the_reason(tmp_path):
    m = _mod()
    rows = m.plan(["CADCHF", "CADJPY", "NZDCAD"], root=str(tmp_path))
    assert [r["symbol"] for r in rows] == ["CADCHF", "CADJPY", "NZDCAD"]
    for r in rows:
        assert "мёртвая книга" in r["skip"]
        assert "arms" not in r


def test_dead_book_symbols_get_no_pad_row(tmp_path):
    m = _mod()
    rows = m.pad_table(["CADJPY"], root=str(tmp_path))
    assert rows[0]["skip"] and "pad" not in rows[0]
    txt = m.pad_table_text(rows)
    assert "CADJPY" in txt and "мёртвая книга" in txt


def test_alfa_snapshot_has_no_quote_for_the_dead_book():
    m = _mod()
    assert not (set(m.DEAD_BOOK) & set(m.ALFA_MEDIAN_PIPS))


# --- руки ----------------------------------------------------------------

def test_realmoney_arm_carries_the_pad_and_control_does_not():
    m = _mod()
    base = {"lots_base_buy": 0.02, "lots_base_sell": 0.02, "symbol": "EURUSD"}
    arms = m.arms_for(base, 1.6)
    assert set(arms) == {"control", "realmoney"}
    assert "spread_pad_pips" not in arms["control"]
    assert arms["realmoney"]["spread_pad_pips"] == 1.6
    assert "symbol" not in arms["control"] and "symbol" not in arms["realmoney"]
    # всё остальное - тот же конфиг, иначе руки отличались бы не профилем
    assert {k: v for k, v in arms["realmoney"].items() if k != "spread_pad_pips"} == arms["control"]


def test_zero_pad_is_refused_because_the_arm_would_copy_the_control():
    m = _mod()
    with pytest.raises(SystemExit):
        m.arms_for({"lots_base_buy": 0.01}, 0.0)


def test_pad_is_one_field_and_both_sides_pay_it():
    """spread_pad_pips - поле ВСЕГО конфига: у SupervisorConfig нет вариантов
    _base_buy/_base_sell, а движок раздвигает bid и ask на пад/2 каждый вокруг
    середины - значит покупка и продажа платят поровну, круг платит весь пад."""
    import pandas as pd
    from python_bridge.config import SupervisorConfig
    from python_bridge.engine.fills import pad_spread
    names = {f.name for f in SupervisorConfig.__dataclass_fields__.values()}
    assert "spread_pad_pips" in names
    assert not [n for n in names if n.startswith("spread_pad_pips_")]
    t = pd.DataFrame({"bid": [1.10000], "ask": [1.10010]})
    out = pad_spread(t, 2.0, 0.0001)
    assert abs(float(out["ask"].iloc[0]) - 1.10020) < 1e-9      # +1.0 пипса продавцу
    assert abs(float(out["bid"].iloc[0]) - 1.09990) < 1e-9      # -1.0 пипса покупателю


def test_leverage_flag_differs_only_on_the_realmoney_arm():
    m = _mod()
    c, r = m.flags_for("control", 90000), m.flags_for("realmoney", 90000)
    assert c[c.index("--account-leverage") + 1] == str(m.LAB_LEVERAGE) == "500"
    assert r[r.index("--account-leverage") + 1] == str(m.REAL_LEVERAGE) == "40"
    strip = lambda f: [x for i, x in enumerate(f)                       # noqa: E731
                       if f[i - 1] != "--account-leverage" and x != "--account-leverage"]
    assert strip(c) == strip(r)
    for need in ("--check-stop-out", "--truncate-at-stop-out", "--enable-swap",
                 "--enable-commission", "--reference-deposit"):
        assert need in c and need in r
    assert c[c.index("--reference-deposit") + 1] == "90000"


# --- возобновляемость ----------------------------------------------------

def test_catalog_is_named_by_symbol_and_champion():
    m = _mod()
    assert os.path.basename(m.catalog_dir("EURUSD", "6942bdb4")) == "T215_REALMONEY_EURUSD__p6942bdb4"


def test_pending_arms_skips_the_cards_already_in_the_catalog(tmp_path):
    m = _mod()
    cat = tmp_path / "T215_REALMONEY_EURUSD__pdeadbeef"
    cat.mkdir()
    arms = {"control": {}, "realmoney": {}}
    assert m.pending_arms(str(cat), arms) == ["control", "realmoney"]
    (cat / "control.json").write_text("{}", encoding="utf-8")
    assert m.pending_arms(str(cat), arms) == ["realmoney"]
    (cat / "realmoney.json").write_text("{}", encoding="utf-8")
    assert m.pending_arms(str(cat), arms) == []


def test_run_dispatches_once_per_missing_arm_and_skips_a_finished_symbol(tmp_path, monkeypatch):
    m = _mod()
    done = tmp_path / "run_catalog" / "T215_REALMONEY_EURGBP__pdone1234"
    done.mkdir(parents=True)
    for arm in ("control", "realmoney"):
        (done / ("%s.json" % arm)).write_text("{}", encoding="utf-8")
    todo = tmp_path / "run_catalog" / "T215_REALMONEY_EURUSD__ptodo5678"
    rows = [
        {"symbol": "EURGBP", "run_id": "done1234", "list": "T215", "passported": True,
         "source": "x", "pad": 1.9, "tape": 0.4, "alfa": 2.0, "date_to": "2026-07-15",
         "catalog": str(done), "arms": {"control": {}, "realmoney": {"spread_pad_pips": 1.9}},
         "deposit": 90000},
        {"symbol": "EURUSD", "run_id": "todo5678", "list": "T215", "passported": True,
         "source": "y", "pad": 1.6, "tape": 0.1, "alfa": 1.4, "date_to": "2026-07-15",
         "catalog": str(todo), "arms": {"control": {}, "realmoney": {"spread_pad_pips": 1.6}},
         "deposit": 90000},
    ]
    monkeypatch.setattr(m, "plan", lambda *a, **k: rows)
    calls = []

    def fake_dispatch(name, jobs, symbol, date_from, date_to, flags, cat, **kw):
        calls.append({"jobs": jobs, "symbol": symbol, "flags": flags, "cat": cat, "kw": kw})
        return {k: {"ok": True} for k in jobs}, {}

    # EURGBP's cards carry no resume fingerprint (T-503): without the key the run refuses,
    # with it they are accepted as computed - the skip this test pins
    with pytest.raises(SystemExit, match="--accept-unfingerprinted"):
        m.run(["EURGBP", "EURUSD"], 90000, 6, root=str(tmp_path), dispatch=fake_dispatch)
    assert calls == []
    m.run(["EURGBP", "EURUSD"], 90000, 6, root=str(tmp_path), dispatch=fake_dispatch,
          accept_unfingerprinted=True)
    assert [c["symbol"] for c in calls] == ["EURUSD", "EURUSD"]       # EURGBP уже посчитан
    assert [list(c["jobs"])[0] for c in calls] == ["control", "realmoney"]
    lev = [c["flags"][c["flags"].index("--account-leverage") + 1] for c in calls]
    assert lev == ["500", "40"]
    assert "spread_pad_pips" not in calls[0]["jobs"]["control"]
    assert calls[1]["jobs"]["realmoney"]["spread_pad_pips"] == 1.6
    assert all(c["kw"]["allow_local_fallback"] is False for c in calls)
    assert all(c["kw"]["job_timeout"] == 10800 for c in calls)
    assert all(c["kw"]["remote_max_workers"] == 6 for c in calls)
    assert json.load(io.open(os.path.join(str(todo), "manifest.json"), encoding="utf-8"))["pad_pips"] == 1.6


# --- сводка --------------------------------------------------------------

def test_summary_counts_only_the_symbols_judged():
    m = _mod()
    rows = [{"symbol": "A", "judged": True, "passed": True},
            {"symbol": "B", "judged": True, "passed": False},
            {"symbol": "C", "judged": True, "passed": True},
            {"symbol": "D", "skip": "мёртвая книга"},
            {"symbol": "E", "skip": "посчитано рук 1 из 2"}]
    assert m.summarize(rows) == (2, 3)
    assert m.summarize([]) == (0, 0)


def _card(arm: str, symbol: str, liq: float, floor: float, deposit: int = 90000) -> dict:
    cycles = [{"open_time": "%d-03-01" % y, "close_time": "%d-03-05" % y, "closed": True,
               "profit": liq / 8.0, "direction": d, "lifetime_hours": 96, "levels": 15}
              for y in (2022, 2023, 2024, 2025) for d in (1, -1)]
    return {"study": "t215_realmoney", "key": arm, "symbol": symbol,
            "window": ["2022-06-01", "2026-07-15"],
            "worker_flags": ["--enable-swap", "--enable-commission",
                             "--reference-deposit", str(deposit)],
            "payload": {"metrics": {"net_profit_liquidation": liq, "equity_max_drawdown": -floor,
                                    "trades": 1000, "cycles": 8},
                        "cycles": cycles, "stop_out": {"outcome": {"stopped_out": False}}}}


def test_report_prints_the_paired_table_and_the_passport_count(tmp_path, monkeypatch):
    """Сквозь отчёт: судья подменён (настоящий читает H1-ленту), но счёт,
    таблица и сводка - настоящие."""
    m = _mod()
    import champion_judge as cj
    champs = []
    for sym, rid, ok in (("EURUSD", "aaaa1111", True), ("EURCAD", "bbbb2222", False)):
        catalog = tmp_path / "run_catalog" / ("T215_PASSPORT_%s" % sym)
        catalog.mkdir(parents=True)
        src = catalog / ("%s_NA_NA_NA_BS_%s.json" % (sym, rid))
        src.write_text(json.dumps({"run_id": rid, "config": {"lots_base_buy": 0.01}}), encoding="utf-8")
        champs.append({"symbol": sym, "run_id": rid, "catalog": "T215_PASSPORT_%s" % sym,
                       "top": [{"rank": 1, "run_id": rid,
                                "source": "run_catalog/T215_PASSPORT_%s/%s" % (sym, src.name)}]})
        cat = tmp_path / "run_catalog" / ("T215_REALMONEY_%s__p%s" % (sym, rid))
        cat.mkdir(parents=True)
        (cat / "control.json").write_text(json.dumps(_card("control", sym, 12000.0, 3000.0)), encoding="utf-8")
        (cat / "realmoney.json").write_text(json.dumps(_card("realmoney", sym, 9000.0, 3600.0)), encoding="utf-8")
        (cat / "manifest.json").write_text(json.dumps(
            {"symbol": sym, "run_id": rid, "pad_pips": 1.6, "tape_pips": 0.1, "alfa_pips": 1.4,
             "tape_samples": 28323, "tape_slice": "%s_x.parquet" % sym, "date_to": "2026-07-15",
             "arms": {"control": {"lots_base_buy": 0.01},
                      "realmoney": {"lots_base_buy": 0.01, "spread_pad_pips": 1.6}}}), encoding="utf-8")
    lists = tmp_path / "run_catalog" / "T215_CHAMPIONS"
    lists.mkdir(parents=True)
    (lists / "champions.json").write_text(json.dumps(champs), encoding="utf-8")
    monkeypatch.setattr(m, "catalog_dir",
                        lambda sym, rid: str(tmp_path / "run_catalog" /
                                             ("T215_REALMONEY_%s__p%s" % (sym.upper(), rid))))
    monkeypatch.setattr(cj, "judge_card",
                        lambda card, symbol, profile="lab-4y", card_ref="": {
                            "passed": symbol == "EURUSD", "hard_fail": [] if symbol == "EURUSD" else ["no_dead_side"],
                            "warn": [], "criteria": {}})
    out = tmp_path / "T215_realmoney.txt"
    txt = m.report(["EURUSD", "EURCAD", "CADJPY"], 90000, root=str(tmp_path), out=str(out))
    assert "ИТОГ: паспорт выжил у 1 из 2 символов" in txt
    assert "ПРЕДСКАЗАНИЕ ДО ПРОГОНА" in txt and txt.index("ПРЕДСКАЗАНИЕ") < txt.index("СВОДКА")
    assert "ПАРНЫЙ СЧЁТ против контроля" in txt          # таблица идёт через verdict_table
    assert "сделок" in txt                               # колонка оборота
    assert "мёртвая книга" in txt                        # CADJPY назван с причиной
    assert "no_dead_side" in txt                         # отказ назван критерием
    tail = txt.split("СВОДКА ПО СИМВОЛАМ", 1)[1]
    assert "сделок" in tail.splitlines()[1]               # оборот и в сводке, не только в паре
    row = [ln for ln in tail.splitlines() if ln.startswith("EURUSD")][0]
    assert "1000" in row and "+20.0" in row and "выжил" in row and "нет" in row
    assert out.exists() and out.read_text(encoding="utf-8") == txt


def _mini_tree(tmp_path, monkeypatch, m, liq_rm=9600.0, floor_rm=3400.0, lev_rm="40"):
    rid = "eeee5555"
    cat = tmp_path / "run_catalog" / ("T215_REALMONEY_EURUSD__p%s" % rid)
    cat.mkdir(parents=True)
    c = _card("control", "EURUSD", 12000.0, 3000.0)
    c["worker_flags"] += ["--account-leverage", "500"]
    r = _card("realmoney", "EURUSD", liq_rm, floor_rm)
    r["worker_flags"] += ["--account-leverage", lev_rm]
    (cat / "control.json").write_text(json.dumps(c), encoding="utf-8")
    (cat / "realmoney.json").write_text(json.dumps(r), encoding="utf-8")
    (cat / "manifest.json").write_text(json.dumps({"symbol": "EURUSD", "pad_pips": 1.6}), encoding="utf-8")
    monkeypatch.setattr(m, "catalog_dir", lambda sym, _r: str(cat))
    monkeypatch.setattr(m, "champion_of", lambda sym, root=None: {"run_id": rid, "list": "T215"})
    return cat


def test_verify_accepts_a_mini_whose_pad_actually_moved_the_numbers(tmp_path, monkeypatch, capsys):
    m = _mod()
    _mini_tree(tmp_path, monkeypatch, m)
    assert m.verify(["EURUSD"], root=str(tmp_path)) == 0
    assert "изменённый путь сработал" in capsys.readouterr().out


def test_verify_refuses_when_the_arms_came_back_identical(tmp_path, monkeypatch, capsys):
    """Рука, вернувшая копию базы, - тот самый отказ, ради которого правило
    мини-прогона существует: пад не дошёл до движка, а прогон «успешен»."""
    m = _mod()
    _mini_tree(tmp_path, monkeypatch, m, liq_rm=12000.0, floor_rm=3000.0)
    assert m.verify(["EURUSD"], root=str(tmp_path)) == 1
    assert "СОВПАЛИ" in capsys.readouterr().out


def test_verify_refuses_when_the_leverage_did_not_travel(tmp_path, monkeypatch, capsys):
    m = _mod()
    _mini_tree(tmp_path, monkeypatch, m, lev_rm="500")
    assert m.verify(["EURUSD"], root=str(tmp_path)) == 1
    assert "плечо в карточках" in capsys.readouterr().out


def test_verify_refuses_a_half_computed_symbol(tmp_path, monkeypatch, capsys):
    m = _mod()
    cat = _mini_tree(tmp_path, monkeypatch, m)
    os.remove(os.path.join(str(cat), "realmoney.json"))
    assert m.verify(["EURUSD"], root=str(tmp_path)) == 1
    assert "посчитано рук 1 из 2" in capsys.readouterr().out


def test_report_says_which_arm_is_missing_instead_of_counting_it(tmp_path, monkeypatch):
    m = _mod()
    rid = "cccc3333"
    cat = tmp_path / "run_catalog" / ("T215_REALMONEY_EURUSD__p%s" % rid)
    cat.mkdir(parents=True)
    (cat / "control.json").write_text(json.dumps(_card("control", "EURUSD", 12000.0, 3000.0)), encoding="utf-8")
    (cat / "manifest.json").write_text(json.dumps({"symbol": "EURUSD", "pad_pips": 1.6,
                                                   "tape_pips": 0.1, "alfa_pips": 1.4}), encoding="utf-8")
    monkeypatch.setattr(m, "catalog_dir", lambda sym, r: str(cat))
    monkeypatch.setattr(m, "champion_of", lambda sym, root=None: {"run_id": rid, "list": "T215"})
    txt = m.report(["EURUSD"], 90000, root=str(tmp_path), out=str(tmp_path / "r.txt"))
    assert "посчитано рук 1 из 2" in txt
    assert "ИТОГ: паспорт выжил у 0 из 0 символов" in txt


def test_stamp_writes_the_verdict_into_the_champions_list(tmp_path):
    import importlib.util, json, os
    spec = importlib.util.spec_from_file_location("rm_t", os.path.join(ROOT, "scripts", "t215_realmoney.py"))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    lst_dir = tmp_path / "run_catalog" / "T215_CHAMPIONS"
    lst_dir.mkdir(parents=True)
    (tmp_path / "docs" / "reports").mkdir(parents=True)
    (lst_dir / "champions.json").write_text(json.dumps([{"symbol": "GBPUSD", "run_id": "aa"}, {"symbol": "EURUSD", "run_id": "bb"}]), encoding="utf-8")
    summary = [{"symbol": "GBPUSD", "passed": False, "ratio": 1.19, "ratio_ctrl": 3.22, "pad": 1.9, "hard_fail": ["no_dead_side"]},
               {"symbol": "EURUSD", "passed": True, "ratio": 3.37, "ratio_ctrl": 3.85, "pad": 1.6, "hard_fail": []},
               {"symbol": "CADCHF", "skip": "нет котировки"}]
    assert m.stamp_champions(summary, str(tmp_path)) == 2
    lst = json.loads((lst_dir / "champions.json").read_text(encoding="utf-8"))
    by = {e["symbol"]: e["realmoney"] for e in lst}
    assert by["GBPUSD"]["passport"] is False and by["GBPUSD"]["hard_fail"] == ["no_dead_side"]
    assert by["EURUSD"]["passport"] is True and by["EURUSD"]["ratio"] == 3.37
    assert (tmp_path / "docs" / "reports" / "T215_passport_champions.json").exists()


def test_extra_arm_cbm2_rides_on_the_realmoney_config():
    import importlib.util, os
    spec = importlib.util.spec_from_file_location("rm_arm", os.path.join(ROOT, "scripts", "t215_realmoney.py"))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    m.EXTRA_ARMS = ("cbm2",)
    arms = m.arms_for({"symbol": "EURUSD", "lots_base_buy": 0.01, "vol_candle_max_size": 15}, 1.6)
    assert set(arms) == {"control", "realmoney", "realmoney_cbm2"}
    assert arms["realmoney_cbm2"]["spread_pad_pips"] == 1.6
    assert arms["realmoney_cbm2"]["close_basket_at_floating_money_base_buy"] == 2.0
    assert arms["realmoney_cbm2"]["vol_candle_max_size"] == 15         # the card's own filter stays
    assert "close_basket_at_floating_money_base_buy" not in arms["realmoney"]
    assert "--account-leverage" in m.flags_for("realmoney_cbm2")
    assert m.flags_for("realmoney_cbm2")[m.flags_for("realmoney_cbm2").index("--account-leverage") + 1] == str(m.REAL_LEVERAGE)
    m.EXTRA_ARMS = ()
    assert set(m.arms_for({"lots_base_buy": 0.01}, 1.0)) == {"control", "realmoney"}


def test_stale_study_lock_is_taken_over_and_a_live_one_is_not(tmp_path):
    import importlib.util, os
    spec = importlib.util.spec_from_file_location("rm_lock", os.path.join(ROOT, "scripts", "t215_realmoney.py"))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    lock = str(tmp_path / "x.lock")
    os.makedirs(lock)                                     # an old lock without an owner: stale
    assert m.take_study_lock(lock) is True
    assert open(os.path.join(lock, "owner.pid")).read().strip() == str(os.getpid())
    open(os.path.join(lock, "owner.pid"), "w").write(str(os.getppid()))   # another LIVE process holds it
    assert m.take_study_lock(lock) is False
    open(os.path.join(lock, "owner.pid"), "w").write("999999999")   # a dead owner
    assert m.take_study_lock(lock) is True


def test_arms_with_the_same_flags_go_to_the_farm_in_ONE_dispatch():
    """08.09: подача шла по одной руке на вызов, и символ отдавал ферме одно
    задание, сколько бы рук ни ждало - 120 ядер стояли при пяти воркерах.

    Проверяется ОБЕ стороны решения: руки с одинаковыми флагами склеиваются в
    одну подачу, а руки с РАЗНЫМ плечом (профиль alfa: control лабораторное,
    realmoney боевое) остаются разными подачами - иначе карточка соврала бы о
    флагах, с которыми считалась.
    """
    import importlib.util, os
    spec = importlib.util.spec_from_file_location("rm_groups", os.path.join(ROOT, "scripts", "t215_realmoney.py"))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)

    m.set_profile("robo")                       # плечо у всех рук одно
    groups = m.arm_groups(["realmoney", "realmoney_probe3", "realmoney_probe12"])
    assert len(groups) == 1, groups
    assert sorted(groups[0][1]) == ["realmoney", "realmoney_probe12", "realmoney_probe3"]

    m.set_profile("alfa")                       # control 1:500, realmoney 1:40
    groups = m.arm_groups(["control", "realmoney", "realmoney_probe3"])
    assert len(groups) == 2, groups
    by_arm = {a: flags for flags, arms in groups for a in arms}
    assert by_arm["control"] != by_arm["realmoney"]
    assert by_arm["realmoney"] == by_arm["realmoney_probe3"]
    assert sorted(next(arms for flags, arms in groups if len(arms) == 2)) == \
        ["realmoney", "realmoney_probe3"]
    m.set_profile("alfa")
