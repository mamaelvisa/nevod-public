# -*- coding: utf-8 -*-
"""T-233 п.1-2: ПАСПОРТ ПО ФОЛДАМ - профиль "fold" судьи и его проводка в
walk-forward.

ЧТО ЭТИ ТЕСТЫ СТЕРЕГУТ. Паспорт (T-215) требует окна >= 1000 дней, поэтому
применим только к четырёхлетним карточкам, отобранным на всей ленте - то есть
каждый паспортный чемпион внутривыборочный по построению. Честная проверка
самой ЦЕЛИ «паспорт» - walk-forward: отбор по паспорту на IS фолда, проверка на
OOS. Фолд длиной 548 дней под профилем lab-4y отказал бы КАЖДОМУ испытанию по
window_days, а has_monster по всей ленте отказал бы девяти фолдам из десяти по
причине, не имеющей отношения к конфигу. Профиль "fold" меняет ровно эти два
критерия - и тесты здесь проверяют, что ровно эти два и ни один другой, что
lab-4y не сдвинулся ни на бит, и что имя профиля доезжает от флага драйвера до
судьи, а не теряется по дороге (тогда «паспортная кампания» судила бы не то,
чем назвалась).

Прибор, а не арифметика движка: @pytest.mark.guard, гоняется на каждом коммите.
"""
import dataclasses
import importlib.util
import json
import os
import sys

import pytest

pytestmark = pytest.mark.guard

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))


def _load(name: str, rel: str):
    spec = importlib.util.spec_from_file_location(name, os.path.join(ROOT, *rel.split("/")))
    m = importlib.util.module_from_spec(spec)
    sys.modules[name] = m
    spec.loader.exec_module(m)
    return m


@pytest.fixture()
def cj():
    return _load("cj_t233", "scripts/champion_judge.py")


@pytest.fixture()
def wf():
    return _load("wf_t233", "scripts/walk_forward.py")


# --- карточки -----------------------------------------------------------------

def _cycles(y0: int, y1: int):
    """Обе стороны в каждом календарном году окна, корзины по четверо суток."""
    out = []
    for year in range(y0, y1 + 1):
        for d in (1, -1):
            out.append({"direction": d, "levels": 4,
                        "open_time": "%d-07-03T00:00:00" % year,
                        "close_time": "%d-07-07T00:00:00" % year,
                        "lifetime_hours": 96.0, "profit": 10.0, "closed": True})
    return out


def _card(w0: str, w1: str, deposit: float = 10000.0):
    from python_bridge.config import SupervisorConfig
    cfg = dataclasses.asdict(SupervisorConfig(symbol="EURGBP"))
    cfg.pop("symbol", None)
    return {"window": [w0, w1], "config": cfg,
            "test_runs": [{"deposit": deposit,
                           "worker_flags": ["--reference-deposit", str(deposit),
                                            "--enable-swap", "--enable-commission"],
                           "metrics": {"net_profit_liquidation": 500.0,
                                       "equity_max_drawdown": -250.0},
                           "cycles": _cycles(int(w0[:4]), int(w1[:4]))}]}


def _tape(cj_mod, monkeypatch, tape_size: float, tape_date: str,
          window_size: float, window_date: str):
    """Подменить ЛЕНТУ: (дата, величина) самой большой экскурсии по всей ленте
    и внутри окна. Настоящий поиск по паркету проверяется отдельно ниже."""
    def fake(symbol, span_days, w0=None, w1=None):
        if w0 and w1:
            return (window_date, window_size) if w0 <= window_date <= w1 else (None, None)
        return tape_date, tape_size
    monkeypatch.setattr(cj_mod, "max_excursion", fake)


# --- п.1: профиль fold --------------------------------------------------------

def test_profile_fold_exists_and_moves_exactly_two_thresholds(cj):
    """Профиль есть, и от lab-4y он отличается ровно окном и монстром."""
    fold, lab = cj.POLICY["fold"], cj.POLICY["lab-4y"]
    assert fold["MIN_WINDOW_DAYS"] == 360 and lab["MIN_WINDOW_DAYS"] == 1000
    assert fold["MONSTER_FRACTION"] and "MONSTER_FRACTION" not in lab
    for k in ("MAX_BASKET_DAYS", "SPAN_DAYS", "HARD", "SOFT"):
        assert fold[k] == lab[k], k


def test_a_card_that_passes_lab4y_passes_fold(cj, monkeypatch):
    """Первая проверка задания: паспортный на четырёх годах - паспортный и как
    фолд. Профиль fold ослабляет два порога и не ужесточает ни одного."""
    _tape(cj, monkeypatch, 10.0, "2023-06-01", 9.0, "2023-06-01")
    card = _card("2022-06-01", "2026-06-01")
    lab = cj.judge_card(card, "EURGBP", "lab-4y", "x")
    fold = cj.judge_card(card, "EURGBP", "fold", "x",
                         is_window=("2022-06-01", "2026-06-01"))
    assert lab["passed"], lab["hard_fail"]
    assert fold["passed"], fold["hard_fail"]
    assert fold["profile"] == "fold" and lab["profile"] == "lab-4y"


def test_a_400_day_window_fails_lab4y_and_passes_fold(cj, monkeypatch):
    """Вторая проверка задания: окно 400 дней - это отказ по window_days у
    lab-4y (нужно 1000) и проход у fold (нужно 360)."""
    _tape(cj, monkeypatch, 10.0, "2022-09-01", 9.0, "2022-09-01")
    card = _card("2022-06-01", "2023-07-06")            # ровно 400 дней
    lab = cj.judge_card(card, "EURGBP", "lab-4y", "x")
    fold = cj.judge_card(card, "EURGBP", "fold", "x",
                         is_window=("2022-06-01", "2023-07-06"))
    assert "window_days" in lab["hard_fail"], lab["criteria"]["window_days"]
    assert fold["criteria"]["window_days"]["ok"], fold["criteria"]["window_days"]
    assert fold["passed"], fold["hard_fail"]


def test_monster_outside_the_is_window_refuses_lab4y_and_passes_fold(cj, monkeypatch):
    """Третья проверка задания: монстр ленты ЗА окном. lab-4y ищет его по всей
    ленте и отказывает; fold спрашивает окно о его СОБСТВЕННОЙ экскурсии."""
    _tape(cj, monkeypatch, 10.0, "2025-06-01", 6.0, "2023-01-15")
    card = _card("2022-06-01", "2023-12-01")
    lab = cj.judge_card(card, "EURGBP", "lab-4y", "x")
    fold = cj.judge_card(card, "EURGBP", "fold", "x",
                         is_window=("2022-06-01", "2023-12-01"))
    assert "has_monster" in lab["hard_fail"], lab["criteria"]["has_monster"]
    assert fold["criteria"]["has_monster"]["ok"], fold["criteria"]["has_monster"]
    assert "0.60" in fold["criteria"]["has_monster"]["note"]


def test_fold_still_refuses_a_blind_window(cj, monkeypatch):
    """Ослабление - не отмена: экскурсия окна ниже доли ленты, и паспорта нет.
    Иначе has_monster у профиля fold был бы критерием, который всегда «да»."""
    _tape(cj, monkeypatch, 10.0, "2025-06-01", 2.0, "2023-01-15")
    fold = cj.judge_card(_card("2022-06-01", "2023-12-01"), "EURGBP", "fold", "x")
    assert "has_monster" in fold["hard_fail"], fold["criteria"]["has_monster"]


def test_360_is_a_floor_not_a_threshold(cj, monkeypatch):
    """Окно 300 дней отказано и профилем fold: пол 360 дней режет фолд, который
    слишком короток, чтобы судить по нему вообще."""
    _tape(cj, monkeypatch, 10.0, "2022-09-01", 9.0, "2022-09-01")
    r = cj.judge_card(_card("2022-06-01", "2023-03-28"), "EURGBP", "fold", "x")
    assert "window_days" in r["hard_fail"], r["criteria"]["window_days"]


def test_is_window_must_be_covered_by_the_card(cj, monkeypatch):
    """Карточка с окном короче IS своего фолда - не карточка этого фолда."""
    _tape(cj, monkeypatch, 10.0, "2022-09-01", 9.0, "2022-09-01")
    r = cj.judge_card(_card("2022-06-01", "2023-12-01"), "EURGBP", "fold", "x",
                      is_window=("2022-06-01", "2026-06-01"))
    assert "window_days" in r["hard_fail"], r["criteria"]["window_days"]


def test_a_card_ending_days_early_still_covers_its_fold(cj, monkeypatch):
    """ЗАМЕР 07.09 (T58_EURGBP fold5): окно карточки считается по её сделкам и
    кончается на 2 дня раньше окна кампании - 545 дней против IS в 547. Без
    допуска window_days отказал бы за бухгалтерию, а не за конфиг."""
    _tape(cj, monkeypatch, 10.0, "2024-01-01", 9.0, "2024-01-01")
    r = cj.judge_card(_card("2023-09-01", "2025-02-27"), "EURGBP", "fold", "x",
                      is_window=("2023-09-01", "2025-03-01"))
    assert r["criteria"]["window_days"]["ok"], r["criteria"]["window_days"]
    short = cj.judge_card(_card("2023-09-01", "2024-11-01"), "EURGBP", "fold", "x",
                          is_window=("2023-09-01", "2025-03-01"))
    assert not short["criteria"]["window_days"]["ok"]      # допуск не дыра


def test_in_window_search_is_confined_to_the_window(cj, monkeypatch):
    """НАСТОЯЩИЙ поиск по ленте, а не подмена: у синтетической ленты монстр 10.0
    стоит в 2025 году, а внутри окна 2022-06..2023-12 живёт экскурсия 6.0.
    Именно это отличает «монстр внутри окна» от «монстр ленты внутри окна»."""
    pd = pytest.importorskip("pandas")
    import numpy as np
    hours = pd.date_range("2022-01-01", "2025-12-31", freq="h", tz="UTC")
    price = np.full(len(hours), 100.0)
    inside = (hours >= pd.Timestamp("2023-01-01", tz="UTC")) & \
             (hours < pd.Timestamp("2023-01-20", tz="UTC"))
    outside = (hours >= pd.Timestamp("2025-06-01", tz="UTC")) & \
              (hours < pd.Timestamp("2025-06-20", tz="UTC"))
    price[inside] = 106.0
    price[outside] = 110.0
    df = pd.DataFrame({"time": (hours.view("int64") // 10 ** 9).astype("int64"),
                       "high": price, "low": price})
    monkeypatch.setattr(cj.glob, "glob", lambda pat: [
        os.path.join("tick_cache", "EURGBP_H1_2022-01-01_2025-12-31_deadbeef_rates.parquet")])
    monkeypatch.setattr(pd, "read_parquet", lambda p, columns=None: df)

    tape_date, tape_size = cj.max_excursion("EURGBP", 60)
    win_date, win_size = cj.max_excursion("EURGBP", 60, "2022-06-01", "2023-12-01")
    assert tape_date.startswith("2025-06") and round(tape_size, 1) == 10.0
    assert win_date.startswith("2023-01") and round(win_size, 1) == 6.0
    ok_fold, note = cj.crit_has_monster("EURGBP", "2022-06-01", "2023-12-01",
                                        cj.POLICY["fold"])
    ok_lab, _ = cj.crit_has_monster("EURGBP", "2022-06-01", "2023-12-01",
                                    cj.POLICY["lab-4y"])
    assert ok_fold and not ok_lab, note


def test_a_fold_certificate_is_not_a_four_year_passport(cj, tmp_path, monkeypatch):
    """require_cert(profile="lab-4y") не принимает паспорт по фолду: это более
    слабое утверждение, и молча засчитать его значило бы завести номинального
    чемпиона второго рода."""
    monkeypatch.setattr(cj, "CERT_DIR", str(tmp_path))
    card = os.path.join(ROOT, "run_catalog", "X", "abc.json")
    cj.write_cert({"judge_version": cj.JUDGE_VERSION, "profile": "fold",
                   "passed": True}, card)
    assert cj.require_cert(card) is True
    with pytest.raises(SystemExit) as e:
        cj.require_cert(card, profile="lab-4y")
    assert "fold" in str(e.value)


# --- п.2: проводка профиля и каталоги walk_forward ----------------------------

def _fake_campaign(tmp_path, name="T99_EURGBP", n=3, is_m=18, oos_m=3,
                   ticket_note="WF fold IS 2022-06-01..2023-12-01"):
    from dateutil.relativedelta import relativedelta
    from datetime import datetime
    d0 = datetime(2022, 6, 1)
    folds, cur = {}, d0
    for i in range(n):
        is_e = cur + relativedelta(months=is_m)
        oos_e = is_e + relativedelta(months=oos_m)
        folds["fold%d" % i] = {"is": [cur.strftime("%Y-%m-%d"), is_e.strftime("%Y-%m-%d")],
                               "oos": [is_e.strftime("%Y-%m-%d"), oos_e.strftime("%Y-%m-%d")],
                               "catalog": "run_catalog/%s/fold%d_IS" % (name, i),
                               "phase": "done", "oos_rows": [{"run_id": "r%d" % i}],
                               "ticket": "tid%d" % i}
        cur = cur + relativedelta(months=oos_m)
    base = tmp_path / "run_catalog" / name
    base.mkdir(parents=True)
    (base / "wf_state.json").write_text(json.dumps({"folds": folds}), encoding="utf-8")
    q = tmp_path / "run_catalog" / "_queue"
    q.mkdir(parents=True, exist_ok=True)
    (q / "tid0.json").write_text(json.dumps(
        {"id": "tid0", "note": ticket_note,
         "args": {"symbol": "EURGBP", "n_trials": 35, "deposit": 10000.0,
                  "seed": 42, "tune_ladder": True, "extra": ["--use-ledger-sweep"]}}),
        encoding="utf-8")
    return name


def test_plan_targets_its_own_catalog_and_never_the_base(wf, tmp_path, monkeypatch):
    monkeypatch.setattr(wf, "ROOT", str(tmp_path))
    name = _fake_campaign(tmp_path)
    args = wf.main.__globals__["argparse"].Namespace(
        out_dir=None, catalog_suffix=wf.CAMPAIGN_SUFFIX, geometry_scale=False)
    plan = wf._plan_from_campaign(name, args)
    assert plan["out_dir"].endswith("_PASSFOLD")
    assert name in plan["out_dir"] and plan["out_dir"] != plan["base_dir"]
    assert os.path.abspath(plan["out_dir"]) != os.path.abspath(plan["base_dir"])
    assert (plan["symbol"], plan["is_months"], plan["oos_months"], plan["n_folds"]) \
        == ("EURGBP", 18, 3, 3)
    assert plan["is_days"] == 548


def test_a_campaign_whose_folds_do_not_regenerate_is_refused(wf, tmp_path, monkeypatch):
    """Геометрия СВЕРЯЕТСЯ, а не берётся на слово: фолды, не воспроизводимые из
    (окно, IS, OOS), означают, что база шла по другому правилу - парного суда по
    фолдам с ней не будет, и молча считать восемь кампаний нельзя."""
    monkeypatch.setattr(wf, "ROOT", str(tmp_path))
    name = _fake_campaign(tmp_path, name="T99_BROKEN")
    p = tmp_path / "run_catalog" / name / "wf_state.json"
    st = json.loads(p.read_text(encoding="utf-8"))
    st["folds"]["fold1"]["is"] = ["2022-10-01", "2024-04-01"]      # сдвинут на месяц
    p.write_text(json.dumps(st), encoding="utf-8")
    args = wf.main.__globals__["argparse"].Namespace(
        out_dir=None, catalog_suffix=wf.CAMPAIGN_SUFFIX, geometry_scale=False)
    with pytest.raises(SystemExit) as e:
        wf._plan_from_campaign(name, args)
    assert "фолды не воспроизводятся" in str(e.value)


def test_the_profile_reaches_the_ticket(wf, monkeypatch):
    """Профиль доезжает до кампании: он лежит в люке extra тикета, тем же путём,
    что --use-ledger-sweep. Без этого кампания судила бы паспортом четырёх лет и
    отказала бы каждому испытанию по window_days."""
    from datetime import datetime
    seen = {}

    class _R:
        returncode, stdout, stderr = 0, "queued T1", ""

    def fake_run(argv, **kw):
        seen["argv"] = argv
        return _R()

    monkeypatch.setattr(wf.subprocess, "run", fake_run)
    args = wf.main.__globals__["argparse"].Namespace(
        n_trials=35, no_ladder=False, no_kopilka=False, seed=42, deposit=10000.0,
        direction="both", objective="passport", objectives_by="recf",
        passport_profile="fold", geometry_scale=False, field_overrides=None,
        skip_screen=None, below_floor_ack=None)
    wf._enqueue_campaign("EURGBP", datetime(2022, 6, 1), datetime(2023, 12, 1),
                         "run_catalog/X_PASSFOLD/fold0_IS", args, None)
    payload = json.loads(seen["argv"][seen["argv"].index("--args") + 1])
    assert payload["objective"] == "passport"
    assert payload["extra"] == ["--use-ledger-sweep", "--passport-profile", "fold"]

    from python_bridge.manager.task_types import build_typed_argv
    argv, _cwd = build_typed_argv("campaign", payload)
    i = argv.index("--passport-profile")
    assert argv[i + 1] == "fold", argv[i - 2:i + 2]


def test_the_profile_reaches_the_judge():
    """Последнее звено: профиль настраивает СУДЬЮ. На окне фолда в 548 дней
    lab-4y откладывает оба оконных критерия судье четырёх лет, fold - судит."""
    from datetime import datetime

    from python_bridge import passport_objective as po
    w0, w1 = datetime(2022, 6, 1), datetime(2023, 12, 1)
    ctx_lab = po.configure("EURGBP", w0, w1, deposit=10000.0, profile="lab-4y")
    assert ctx_lab["days"] == 548 and not ctx_lab["window_ok"]
    ctx_fold = po.configure("EURGBP", w0, w1, deposit=10000.0, profile="fold")
    assert ctx_fold["window_ok"], ctx_fold["window_note"]
    assert ctx_fold["P"]["MIN_WINDOW_DAYS"] == 360
    assert "window_days" not in " ".join(po.deferred_criteria())
    with pytest.raises(SystemExit):
        po.configure("EURGBP", w0, w1, profile="folds")     # опечатка ловится


def test_optimizer_carries_the_profile_from_cli_to_configure():
    """Флаг --passport-profile у оптимизатора существует и доезжает до
    optimize(): без этого люк extra донёс бы имя профиля до процесса, который
    его не понимает, и кампания упала бы на разборе аргументов."""
    import inspect

    from python_bridge import optimize_supervisor_config_fast as osf
    assert "passport_profile" in inspect.signature(osf.optimize).parameters
    src = inspect.getsource(osf)
    assert '"--passport-profile"' in src
    assert "passport_profile=args.passport_profile" in src
    assert "profile=passport_profile" in src


def test_dry_run_runs_nothing(wf, tmp_path, monkeypatch, capsys):
    """--dry-run печатает план и НЕ ставит ни одного тикета, не создаёт ни
    одного каталога: это то, что оператор читает перед утверждением."""
    monkeypatch.setattr(wf, "ROOT", str(tmp_path))
    name = _fake_campaign(tmp_path)

    def boom(*a, **kw):
        raise AssertionError("--dry-run поставил тикет")

    monkeypatch.setattr(wf.subprocess, "run", boom)
    monkeypatch.setattr(sys, "argv", [
        "walk_forward.py", "--from-campaign", name, "--objective", "passport",
        "--passport-profile", "fold", "--dry-run"])
    assert wf.main() == 0
    out = capsys.readouterr().out
    assert "профиль паспорта: fold" in out and "_PASSFOLD" in out
    assert "НИЧЕГО НЕ ЗАПУЩЕНО" in out
    assert not (tmp_path / "run_catalog" / (name + "_PASSFOLD")).exists()
    assert not os.path.exists(name + "_PASSFOLD")


def test_profile_without_the_passport_objective_is_refused(wf, monkeypatch, tmp_path):
    """Профиль паспорта при другой цели ничего не судит - и это отказ, а не
    молчаливое «флаг проигнорирован»."""
    monkeypatch.setattr(wf, "ROOT", str(tmp_path))
    name = _fake_campaign(tmp_path)
    monkeypatch.setattr(sys, "argv", [
        "walk_forward.py", "--from-campaign", name, "--passport-profile", "fold",
        "--dry-run"])
    with pytest.raises(SystemExit) as e:
        wf.main()
    assert "passport" in str(e.value)
