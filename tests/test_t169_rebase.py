# -*- coding: utf-8 -*-
"""T-169 x T-180: пересчёт фолдов, чей чемпион нёс ФАНТОМНУЮ сторону.

ЧТО СТЕРЕЖЁТСЯ. 13 из 74 чемпионов фолдов восьми WF-кампаний имеют сторону,
у которой max_lot_base x lots_base округляется в 0.00 лота: её колена
добавлялись НУЛЕВЫМ объёмом - слоты max_open_orders занимали, сетку
раздвигали, риска не несли. С 05.09 ворота T-180 такой конфиг ОТВЕРГАЮТ, и
лесенка дросселя встала на mts43200. Режим --wf-rebase считает те же фолды с
капом 0 (в этом проекте это «без капа») под именами плеч с суффиксом @cap0.

ПОЧЕМУ ФЕЙКОВОЕ ДЕРЕВО, А НЕ ПРОГОН. Всё, что здесь может сломаться, ломается
ДО фермы: не тот фолд, не та сторона, конфиг, который всё равно не проходит
ворота, имя плеча без суффикса (тихое столкновение со старой строкой в общем
runs.json) и подстановка, которая берёт старую строку вместо пересчитанной.
Настоящая ферма ни одного из этих ответов не уточняет, а стоит два часа.

Проверяется ровно то, что нельзя увидеть глазом в отчёте:
  * план называет ФОЛД и СТОРОНУ, и только вырожденные фолды;
  * исправленный конфиг имеет max_lot_base_<side> == 0 и ПРОХОДИТ
    SupervisorConfig.validate(), а исходный - нет (тот же вызов, которым
    отказывает воркер);
  * имена плеч несут @cap0, ключи заданий - fold__плечо@cap0__нога;
  * возобновление видит уже посчитанную ногу @cap0 и не платит за неё дважды;
  * подстановка при суде берёт строку @cap0 вместо старой и не трогает ни
    чужое плечо, ни чужой фолд.
"""
import json
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if os.path.join(ROOT, "scripts") not in sys.path:
    sys.path.insert(0, os.path.join(ROOT, "scripts"))

import t136_wf_exit_family as wf                              # noqa: E402
import t169_mts_ladder as t169                                # noqa: E402
from python_bridge import dispatch                            # noqa: E402
import test_dispatch_isolation as tdi                         # noqa: E402
from test_dispatch_isolation import _FakeFarm                 # noqa: E402

# T-087: стережёт прибор, на котором едет ночь пересчёта (104 ноги фермы).
pytestmark = pytest.mark.guard

SYMBOL = "EURGBP"
CAMPAIGN = "T58_XXX"

#: настоящие числа чемпиона T58_EURGBP fold0: 0.46 x 0.01 = 0.0046 -> 0.00
DEAD_CARD = {"lots_base_buy": 0.01, "lots_base_sell": 0.01,
             "max_lot_base_buy": 8.96, "max_lot_base_sell": 0.46}
LIVE_CARD = {"lots_base_buy": 0.01, "lots_base_sell": 0.01,
             "max_lot_base_buy": 8.0, "max_lot_base_sell": 8.0}


def _fold(cat: str, is_win, oos_win, rid: str) -> dict:
    return {"phase": "done", "oos_rows": [{"x": 1}], "catalog": cat,
            "is": list(is_win), "oos": list(oos_win),
            "is_top": [{"run_id": rid, "is_recf": 2.0}]}


@pytest.fixture()
def tree(tmp_path, monkeypatch):
    """Кампания из двух фолдов: fold0 с мёртвой стороной sell, fold1 здоровый.

    t136 читает и wf_state, и runs.json ОТ СВОЕГО ROOT, поэтому подменяется
    он один - остальное прибор находит сам, как в бою.
    """
    root = tmp_path
    camp = root / "run_catalog" / CAMPAIGN
    for fold, card in (("fold0", DEAD_CARD), ("fold1", LIVE_CARD)):
        cat = camp / (fold + "_IS")
        cat.mkdir(parents=True)
        (cat / f"{SYMBOL}_{fold}beef.json").write_text(
            json.dumps({"run_id": f"{fold}beef", "config": dict(card)}),
            encoding="utf-8")
    (camp / "wf_state.json").write_text(json.dumps({"folds": {
        "fold0": _fold(f"run_catalog/{CAMPAIGN}/fold0_IS",
                       ("2022-06-01", "2023-12-01"),
                       ("2023-12-01", "2024-03-01"), "fold0beef"),
        "fold1": _fold(f"run_catalog/{CAMPAIGN}/fold1_IS",
                       ("2022-09-01", "2024-03-01"),
                       ("2024-03-01", "2024-06-01"), "fold1beef"),
    }}), encoding="utf-8")
    monkeypatch.setattr(wf, "ROOT", str(root))
    monkeypatch.setattr(wf, "CAMPAIGNS", [(CAMPAIGN, SYMBOL)])
    return root


def _plan(tree):
    return t169.rebase_plan(wf, CAMPAIGN, SYMBOL)


# ---------------------------------------------------------------- план ----

def test_plan_names_the_fold_and_the_side(tree):
    plan = _plan(tree)
    assert [p["fold"] for p in plan] == ["fold0"], plan
    assert plan[0]["dead"] == ["sell"], plan[0]
    assert plan[0]["is"] == ("2022-06-01", "2023-12-01")
    assert plan[0]["oos"] == ("2023-12-01", "2024-03-01")
    # здоровый фолд в план не попадает - пересчитывать нечего
    assert all(p["fold"] != "fold1" for p in plan)


def test_corrected_config_uncaps_the_dead_side_and_passes_the_gate(tree):
    plan = _plan(tree)
    fixed = plan[0]["cfg"]
    assert fixed["max_lot_base_sell"] == 0, fixed
    assert fixed["max_lot_base_buy"] == 8.96, fixed        # живую не трогаем
    assert plan[0]["orig"]["max_lot_base_sell"] == 0.46    # карточка цела
    # ТОТ ЖЕ вызов, которым отказывает воркер (supervisor_worker.py:253)
    bad = t169.config_problems(plan[0]["orig"], SYMBOL)
    assert any("T-180" in p and "max_lot_base_sell" in p for p in bad), bad
    assert t169.config_problems(fixed, SYMBOL) == []


def test_a_correction_that_still_fails_the_gate_is_refused(tmp_path,
                                                           monkeypatch, capsys):
    """Исправленный конфиг обязан ПРОЙТИ ворота, иначе фолд не считается.

    Иначе ферма узнаёт про отказ через сорок минут и одним трейсбеком воркера
    вместо одной строки плана."""
    camp = tmp_path / "run_catalog" / CAMPAIGN
    cat = camp / "fold0_IS"
    cat.mkdir(parents=True)
    card = dict(DEAD_CARD, grid_step_base_pips_buy=0)   # дефект НЕ про кап
    (cat / f"{SYMBOL}_fold0beef.json").write_text(
        json.dumps({"run_id": "fold0beef", "config": card}), encoding="utf-8")
    (camp / "wf_state.json").write_text(json.dumps({"folds": {
        "fold0": _fold(f"run_catalog/{CAMPAIGN}/fold0_IS",
                       ("2022-06-01", "2023-12-01"),
                       ("2023-12-01", "2024-03-01"), "fold0beef")}}),
        encoding="utf-8")
    monkeypatch.setattr(wf, "ROOT", str(tmp_path))
    assert t169.rebase_plan(wf, CAMPAIGN, SYMBOL) == []
    assert "ОТКАЗ" in capsys.readouterr().out


def test_the_plan_is_checked_against_the_census_that_counted_13(tree, capsys):
    """Фолд не в состоянии done в план не попадает - и это обязано быть
    СКАЗАНО, иначе короткий план читается как «вырожденных меньше»."""
    assert t169._census_gap(wf, CAMPAIGN, {"fold0"}) == set()
    assert t169._census_gap(wf, CAMPAIGN, set()) == {"fold0"}
    # тот же фолд, но кампания его ещё не досчитала
    p = os.path.join(wf.ROOT, "run_catalog", CAMPAIGN, "wf_state.json")
    st = json.load(open(p, encoding="utf-8"))
    st["folds"]["fold0"]["phase"] = "running"
    open(p, "w", encoding="utf-8").write(json.dumps(st))
    assert t169.rebase_plan(wf, CAMPAIGN, SYMBOL) == []
    assert t169._census_gap(wf, CAMPAIGN, set()) == {"fold0"}
    rc = t169.rebase_plan_report()
    out = capsys.readouterr().out
    assert rc == 0 and "ПЕРЕПИСЬ ВИДИТ БОЛЬШЕ: fold0" in out, out


# ------------------------------------------------------------- задания ----

def test_arm_names_and_job_keys_carry_cap0(tree):
    arms = t169.rebase_arms(wf)
    jobs = t169.rebase_jobs(wf, CAMPAIGN, _plan(tree), arms)
    keys = sorted(k for k, _c, _m, _o in jobs)
    assert keys == sorted(f"fold0__{a}__{leg}"
                          for a in arms for leg in ("is", "oos")), keys
    assert len(keys) == 8, keys                    # 4 плеча x 2 ноги
    assert all("@cap0__" in k for k in keys), keys
    # ключ становится ИМЕНЕМ ФАЙЛА в scratch диспетчера и в фиде фермы
    import re
    assert all(re.fullmatch(r"[A-Za-z0-9_.@-]+", k) for k in keys), keys
    for key, cfg, meta, over in jobs:
        assert cfg["max_lot_base_sell"] == 0, key      # едет ИСПРАВЛЕННЫЙ
        assert meta["arm"].endswith("@cap0") and meta["fold"] == "fold0"
        assert meta["cap0_sides"] == ["sell"], meta
        assert key == f"{meta['fold']}__{meta['arm']}__{meta['leg']}"
        assert not any(k.startswith("max_lot_base_") for k in over), over
    # накладки плеча ложатся ПОВЕРХ поправки, а не вместо неё
    by_arm = {m["arm"]: (c, o) for _k, c, m, o in jobs}
    assert by_arm["mts43200@cap0"][1] == {"min_time_step": 43200}
    assert by_arm["cbm2@cap0"][1] == wf.ARMS["cbm2"]
    assert by_arm["base_il@cap0"][1] == {}
    merged = dict(by_arm["mts43200@cap0"][0]); merged.update(by_arm["mts43200@cap0"][1])
    assert merged["max_lot_base_sell"] == 0 and merged["min_time_step"] == 43200


def test_resume_skips_a_finished_cap0_leg(tree):
    """load_done ключует (фолд, плечо, нога) - суффикс делает строку СВОЕЙ."""
    _d, state = wf.out_paths(CAMPAIGN)
    wf.persist(state, [
        {"arm": "base_il@cap0", "fold": "fold0", "leg": "is", "error": None,
         "net_profit_liquidation": 1.0},
        # чужая строка того же фолда: старое плечо БЕЗ суффикса не считается
        # посчитанным пересчётом, иначе фантом молча пролез бы в вердикт
        {"arm": "base_il", "fold": "fold0", "leg": "oos", "error": None,
         "net_profit_liquidation": 2.0},
        # ошибочная строка - не сделанная работа
        {"arm": "cbm2@cap0", "fold": "fold0", "leg": "is", "error": "boom"}])
    arms = t169.rebase_arms(wf)
    keys = {k for k, _c, _m, _o in t169.rebase_jobs(wf, CAMPAIGN, _plan(tree), arms)}
    assert "fold0__base_il@cap0__is" not in keys
    assert "fold0__base_il@cap0__oos" in keys
    assert "fold0__cbm2@cap0__is" in keys
    assert len(keys) == 7, sorted(keys)


# ----------------------------------------------------------------- суд ----

def test_cap0_view_judges_against_the_rebased_base():
    """judge_campaign прикалывает всё к плечу с именем base_il - вид @cap0
    переименовывает базу, чтобы судить пересчёт против ПЕРЕСЧИТАННОЙ базы."""
    rows = [
        {"arm": "base_il", "fold": "fold0", "leg": "oos", "error": None,
         "recf": 1.0, "net_profit_liquidation": -400.0, "hang": -5.0,
         "worst_floating": -700.0, "trades": 23},
        {"arm": "base_il@cap0", "fold": "fold0", "leg": "is", "error": None,
         "recf": 2.0, "net_profit_liquidation": 100.0, "hang": 0.0,
         "worst_floating": -500.0, "trades": 90},
        {"arm": "base_il@cap0", "fold": "fold0", "leg": "oos", "error": None,
         "recf": 1.0, "net_profit_liquidation": -900.0, "hang": -9.0,
         "worst_floating": -1500.0, "trades": 31},
        {"arm": "mts43200@cap0", "fold": "fold0", "leg": "is", "error": None,
         "recf": 2.0, "net_profit_liquidation": 90.0, "hang": 0.0,
         "worst_floating": -400.0, "trades": 70},
        {"arm": "mts43200@cap0", "fold": "fold0", "leg": "oos", "error": None,
         "recf": 1.5, "net_profit_liquidation": -600.0, "hang": 0.0,
         "worst_floating": -1000.0, "trades": 28},
    ]
    assert t169.cap0_folds(rows) == {"fold0"}
    view = t169.cap0_view(rows)
    assert {r["arm"] for r in view} == {"base_il", "mts43200@cap0"}
    res = wf.judge_campaign(view, ["base_il", "mts43200@cap0"])
    b, m = res["base_il"], res["mts43200@cap0"]
    # база пересчитанная: парная медиана считается от -900, а не от -400
    assert b["med_liq"] == -900.0 and m["paired_med"] == 300.0, (b, m)
    assert m["hangs"] == 0 and b["hangs"] == 1, (b, m)
    assert m["med_trades"] == 28 and b["med_trades"] == 31, (b, m)
    # знак по кампаниям ходит по тем же ключам
    for _coord, key, _better in t169.SIGN_COORDS:
        assert key in b, key


def test_judge_substitution_prefers_the_cap0_row():
    """--wf-judge --rebased: строка @cap0 ЗАМЕЩАЕТ старую строку того же
    (фолд, плечо, нога) и не трогает ни чужой фолд, ни чужое плечо."""
    rows = [
        {"arm": "base_il", "fold": "fold0", "leg": "oos", "error": None,
         "net_profit_liquidation": -413.82, "trades": 23},
        {"arm": "base_il", "fold": "fold9", "leg": "oos", "error": None,
         "net_profit_liquidation": 55.0, "trades": 12},
        {"arm": "mts14400", "fold": "fold0", "leg": "oos", "error": None,
         "net_profit_liquidation": -100.0, "trades": 20},
        {"arm": "base_il@cap0", "fold": "fold0", "leg": "oos", "error": None,
         "net_profit_liquidation": -900.0, "trades": 31},
        {"arm": "mts43200@cap0", "fold": "fold0", "leg": "oos", "error": None,
         "net_profit_liquidation": -800.0, "trades": 28},
        # ошибка не замещает уже посчитанную ногу (merge_rows, T-226)
        {"arm": "mts14400@cap0", "fold": "fold0", "leg": "oos",
         "error": "boom"},
    ]
    out, folds = t169.substitute_cap0(rows)
    assert folds == {"fold0"}
    got = {(r["arm"], r["fold"]): r.get("net_profit_liquidation") for r in out}
    assert got[("base_il", "fold0")] == -900.0, got
    assert got[("base_il", "fold9")] == 55.0, got
    assert got[("mts14400", "fold0")] == -100.0, got
    assert got[("mts43200", "fold0")] == -800.0, got
    assert not any((r.get("arm") or "").endswith("@cap0") for r in out), out
    # сорванная нога пересчёта не подставляется ВОВСЕ: старая строка mts14400
    # остаётся стоять (проверено выше), а ошибка в суд не едет
    assert len(out) == 4, out


def test_side_columns_prove_the_dead_side_traded():
    """Фантомная сторона КОРЗИНЫ открывает (её нулевые колена занимают слоты),
    но лот-секунд не набирает - лот 0.00. Поэтому колонки две, и None там,
    где payload молчит: молчание не должно выглядеть плоским нулём."""
    sb = t169.side_baskets({"cycles": [
        {"direction": 1, "lot_seconds": 7200.0},
        {"direction": -1, "lot_seconds": 3600.0}]})
    assert sb == {"cycles_buy": 1, "cycles_sell": 1,
                  "lotsec_buy": 7200.0, "lotsec_sell": 3600.0}, sb
    assert t169.side_baskets({"metrics": {"cycles": 4}})["cycles_sell"] is None
    assert t169.side_baskets({"cycles": []})["lotsec_sell"] is None
    assert t169.side_baskets({"cycles": [{"direction": -1}]})["lotsec_sell"] is None


def test_rebase_row_builder_is_injected_and_removed():
    """Правка t136 запрещена (соседняя сессия его исполняет), поэтому строитель
    строки ВПРЫСКИВАЕТСЯ - и обязан сниматься, иначе следующий суд в том же
    процессе читал бы чужие колонки."""
    orig = wf.make_row
    with t169.rebase_rows(wf):
        row = wf.make_row(
            {"arm": "base_il@cap0", "fold": "fold0", "leg": "oos",
             "win": ("2023-12-01", "2024-03-01"), "cap0_sides": ["sell"]},
            {"metrics": {"net_profit": 1.0, "net_profit_liquidation": -900.0,
                         "trades": 31},
             "cycles": [{"direction": -1, "lot_seconds": 120.0, "levels": 2}]},
            [], 0.0)
    assert wf.make_row is orig
    assert row["arm"] == "base_il@cap0" and row["leg"] == "oos"
    assert row["cap0_sides"] == ["sell"] and row["cycles_sell"] == 1
    assert row["lotsec_sell"] == 120.0 and row["cycles_buy"] == 0


def _mini_rows(cycles_sell=3, lotsec_sell=3600.0):
    rows = [{"arm": "base_il", "fold": "fold0", "leg": leg, "error": None,
             "net_profit_liquidation": -400.0, "trades": 23, "hang": -50.0}
            for leg in ("is", "oos")]
    for arm in ("base_il", "cbm2", "mts14400", "mts43200"):
        for leg in ("is", "oos"):
            rows.append({"arm": arm + "@cap0", "fold": "fold0", "leg": leg,
                         "error": None, "net_profit_liquidation": -900.0,
                         "trades": 31, "hang": -120.0, "cap0_sides": ["sell"],
                         "cycles_buy": 4, "cycles_sell": cycles_sell,
                         "lotsec_buy": 7200.0, "lotsec_sell": lotsec_sell})
    return rows


def test_the_mini_verdict_needs_the_dead_side_to_trade(tree, capsys):
    """Мини принимается только по числу, которого не может быть без поправки:
    лот-секунды на стороне, у которой кап был 0.0046 лота."""
    _d, state = wf.out_paths(CAMPAIGN)
    wf.persist(state, _mini_rows())
    assert t169.judge_rebase_mini(CAMPAIGN, "fold0") == 0
    assert "ПРИНЯТ" in capsys.readouterr().out


def test_a_silent_side_and_a_missing_column_are_told_apart(tree, capsys):
    """Молчащая сторона - провал поправки; отсутствующая колонка - провал
    ПРИБОРА. Один вердикт на двоих скрыл бы, какой именно."""
    _d, state = wf.out_paths(CAMPAIGN)
    wf.persist(state, _mini_rows(cycles_sell=0, lotsec_sell=0.0))
    assert t169.judge_rebase_mini(CAMPAIGN, "fold0") == 3
    out = capsys.readouterr().out
    assert "МОЛЧИТ" in out and "ОТВЕРГНУТ" in out, out
    blind = [dict(r) for r in _mini_rows()]
    for r in blind:
        r.pop("cycles_sell", None)
        r.pop("lotsec_sell", None)
    _d2, state2 = wf.out_paths("T58_ZZZ")
    wf.persist(state2, blind)
    assert t169.judge_rebase_mini("T58_ZZZ", "fold0") == 3
    assert "КОЛОНКИ НЕТ" in capsys.readouterr().out


def test_an_identical_rebased_row_is_a_failure(tree, capsys):
    """Тождество со старой строкой значит, что исправленный конфиг не доехал
    до воркера - ровно тот провал, ради которого мини и существует."""
    rows = _mini_rows()
    for r in rows:
        if r["arm"] == "base_il@cap0":
            r["net_profit_liquidation"] = -400.0
            r["trades"] = 23
    _d, state = wf.out_paths(CAMPAIGN)
    wf.persist(state, rows)
    assert t169.judge_rebase_mini(CAMPAIGN, "fold0") == 3
    assert "ТОЖДЕСТВО" in capsys.readouterr().out


# ------------------------------------------------------- путь до runs.json --

#: payload, который «ферма» возвращает: корзины обеих сторон, чтобы колонки
#: стороны было чем заполнить, и метрики, из которых t136 строит строку
FARM_PAYLOAD = {
    "metrics": {"net_profit": 1200.0, "net_profit_liquidation": -900.0,
                "trades": 31, "equity_recovery_factor": 0.8},
    "cycles": [{"direction": 1, "levels": 3, "lifetime_hours": 2.0,
                "closed": True, "lot_seconds": 7200.0},
               {"direction": -1, "levels": 2, "lifetime_hours": 1.0,
                "closed": True, "lot_seconds": 3600.0}],
}


def _feed_files() -> list:
    """Файлы подачи диспетчера: scratch/t136_<кампания>/<сессия>/feed/*.json."""
    import glob
    return sorted(glob.glob(os.path.join(
        wf.ROOT, "scratch", f"t136_{CAMPAIGN}", "*", "feed", "*.json")))


def test_cap0_rows_reach_runs_json_through_the_dispatcher(tree, monkeypatch):
    """Весь путь ноги: ключ -> файл подачи -> результат -> строка runs.json.

    Ферма фейковая (трогать её нельзя, и она ничего бы здесь не уточнила), но
    путь настоящий - тот самый python_bridge.dispatch, которым едут ночи.
    Проверяется то, что видно только на нём: «@» в ключе выживает и в имени
    файла подачи, и в разборе строки батча; в задании едет ИСПРАВЛЕННЫЙ
    конфиг; строка ложится под именем плеча @cap0 и несёт колонки стороны.
    """
    arms = t169.rebase_arms(wf)
    jobs = t169.rebase_jobs(wf, CAMPAIGN, _plan(tree), arms)
    keys = [k for k, _c, _m, _o in jobs]
    # die_after_results=1 (умолчание фейка) - это не «канал упал»: диспетчер
    # завершает круг только когда сессия наблюдения закончилась, а все 8 ног
    # к тому моменту уже отчитались одним заходом (потолок 8 слотов + запас
    # подачи 4 больше восьми заданий), поэтому ветка потери не включается
    farm = _FakeFarm(announce=[f"[batch] 1 ok {k}.json 12.3s\n" for k in keys])
    monkeypatch.setattr(dispatch, "subprocess", farm)
    monkeypatch.setattr(dispatch, "_live_terminal_running", lambda: True)
    monkeypatch.setattr(tdi, "PAYLOAD", FARM_PAYLOAD)
    from python_bridge import provenance
    monkeypatch.setattr(provenance, "core_sha256", lambda: "core-test-hash")

    with t169.rebase_rows(wf), t169.farm_slots(8):
        wf.run_remote(CAMPAIGN, SYMBOL, jobs, 0)          # 0 местных слотов

    _d, state = wf.out_paths(CAMPAIGN)
    rows = wf.read_rows(state)
    assert len(rows) == 8, rows
    assert all(r.get("error") is None for r in rows), rows
    assert {r["arm"] for r in rows} == set(arms), rows
    assert {(r["fold"], r["leg"]) for r in rows} == {("fold0", "is"),
                                                     ("fold0", "oos")}
    for r in rows:
        assert r["cap0_sides"] == ["sell"], r
        assert r["cycles_sell"] == 1 and r["lotsec_sell"] == 3600.0, r
        assert r["net_profit_liquidation"] == -900.0 and r["trades"] == 31
        assert r["recf"] == 0.8, r
    # ключ с «@» дошёл до фермы как имя файла и вернулся разобранным
    fed = [c for c in farm.commands if c.startswith("scp ")]
    assert any("fold0__base_il@cap0__is.json" in c for c in fed), fed
    # в задании ехал ИСПРАВЛЕННЫЙ конфиг, а не карточка чемпиона
    feed = [p for p in _feed_files() if "base_il@cap0__is" in p]
    assert feed, "файла подачи нет - задание не дошло до фермы"
    sent = json.load(open(feed[0], encoding="utf-8"))
    assert sent["max_lot_base_sell"] == 0, sent
    assert sent["__date_from__"] == "2022-06-01", sent
