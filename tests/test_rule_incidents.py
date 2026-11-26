# -*- coding: utf-8 -*-
"""Every standing rule that was paid for with an incident keeps that incident
as a test case: the enforcer must still reject the exact shape that once got
through. This is what lets the PROSE of the rules be consolidated without the
checks going vague - a merged rule that stops catching one of these is a
regression, not a simplification (operator, 05.09: «не приведёт ли сведение
правил к их чрезмерному обобщению?»).

Each case names the incident, the date, and the enforcer.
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


def _load(name: str):
    spec = importlib.util.spec_from_file_location(name, os.path.join(SCRIPTS, name + ".py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


# --- ASCII math next to digits (rule of 2026-08-08, extended 08-10) ------------

def test_unicode_minus_next_to_digit_is_caught(tmp_path):
    """08.08: whole drawdown tables rendered as '?2653' in the console."""
    p = tmp_path / "t.md"
    p.write_text("просадка −2653 долларов", encoding="utf-8")
    scan = _load("check_ascii_numbers").scan
    assert scan(str(p)), "минус U+2212 рядом с цифрой прошёл мимо линтера"


def test_multiplication_sign_next_to_digit_is_caught(tmp_path):
    """10.08: '0.5x677' typed with U+00D7 rendered as question marks."""
    p = tmp_path / "t.md"
    p.write_text("порог 0.5×677", encoding="utf-8")
    scan = _load("check_ascii_numbers").scan
    assert scan(str(p)), "знак умножения U+00D7 рядом с цифрой прошёл мимо линтера"


def test_ascii_math_is_clean(tmp_path):
    p = tmp_path / "t.md"
    p.write_text("порог 0.5x677, просадка -2653, окно 3..8, доля <= 5%", encoding="utf-8")
    scan = _load("check_ascii_numbers").scan
    assert not scan(str(p)), "чистая ASCII-математика объявлена нарушением"


# --- FINDINGS claim paths are literal (three blocked commits, 04-05.09) -------

@pytest.mark.parametrize("bad", [
    "docs/reports/T205_*",                       # glob, 04.09
    "docs/reports/T4_sidelot_<SYM>_x2_100k.txt",  # placeholder, 05.09
])
def test_glob_or_placeholder_path_is_a_dead_claim(bad):
    vc = _load("verify_claims")
    text = "* **ВЫВОД** (05.09, отчёты %s).\n" % bad
    claims, _ = vc.collect(text)
    assert any(c.kind == "путь" and c.verdict == vc.BAD for c in claims), \
        "сверщик пропустил путь, которого нет на диске: %s" % bad


def test_real_report_path_is_a_live_claim():
    vc = _load("verify_claims")
    text = "* **ВЫВОД** (05.09, отчёт docs/reports/champion_judge.txt).\n"
    claims, _ = vc.collect(text)
    assert not any(c.kind == "путь" and c.verdict == vc.BAD for c in claims)


# --- champion passport gate (T-215, 05.09) ------------------------------------

def test_card_without_passport_stops_the_driver(tmp_path):
    cj = _load("champion_judge")
    card = tmp_path / "X_NA_NA_NA_BS_deadbeef.json"
    card.write_text("{}", encoding="utf-8")
    with pytest.raises(SystemExit):
        cj.require_cert(str(card))


def test_uncertified_flag_lets_it_run_but_says_so(tmp_path, capsys):
    cj = _load("champion_judge")
    card = tmp_path / "X_NA_NA_NA_BS_deadbeef.json"
    card.write_text("{}", encoding="utf-8")
    assert cj.require_cert(str(card), allow_uncertified=True) is False
    assert "БЕЗ ПАСПОРТА" in capsys.readouterr().out


@pytest.mark.parametrize("driver", ["side_lot_sweep.py", "news_pause_sweep.py",
                                    "t206_volpause_sweep.py", "t211_skim_sweep.py", "kmk_launch.py"])
def test_every_gated_driver_declares_the_uncertified_flag(driver):
    """05.09: the gate read '--uncertified' from sys.argv, but argparse rejected
    the unknown flag first - two dispatchers launched as the T-210 mini-run
    died at 'unrecognized arguments' before a single job."""
    import subprocess
    p = subprocess.run([sys.executable, "-X", "utf8", os.path.join(SCRIPTS, driver), "--help"],
                       capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120)
    assert "--uncertified" in (p.stdout + p.stderr), driver


# --- mini-run judge must count the arms that are MISSING (T-211, 05.09) -------

def _card(name, cycles, income):
    return {"study": "t", "key": name, "symbol": "EURGBP", "window": ["2022-06-01", "2026-07-15"],
            "payload": {"metrics": {"net_profit_liquidation": income, "equity_max_drawdown": -1000.0,
                                    "cycles": len(cycles)}, "cycles": cycles}}


def test_verify_refuses_when_a_capped_arm_left_no_card(tmp_path, monkeypatch):
    """05.09: cap1 failed at validation, left no card, and «no arm violates its
    cap» read as ok - the whole field then shipped with the same defect."""
    m = _load("t211_skim_sweep")
    cat = tmp_path / "cat"
    cat.mkdir()
    (cat / "control.json").write_text(json.dumps(_card("control", [{"levels": 15, "profit": 1.0}], 9725.0)),
                                      encoding="utf-8")
    monkeypatch.setattr(m, "_catalog", lambda s, d: str(cat))
    monkeypatch.setattr(m, "jobs_for", lambda s, mini: {"control": {}, "cap2_s1_tp1": {}})
    assert m.verify("EURGBP", 30000, True) == 1


def test_verify_accepts_when_the_cap_bit(tmp_path, monkeypatch):
    m = _load("t211_skim_sweep")
    cat = tmp_path / "cat"
    cat.mkdir()
    (cat / "control.json").write_text(json.dumps(_card("control", [{"levels": 15, "profit": 1.0}], 9725.0)),
                                      encoding="utf-8")
    (cat / "cap2_s1_tp1.json").write_text(json.dumps(_card("cap2_s1_tp1", [{"levels": 2, "profit": 1.0}], -454.0)),
                                          encoding="utf-8")
    monkeypatch.setattr(m, "_catalog", lambda s, d: str(cat))
    monkeypatch.setattr(m, "jobs_for", lambda s, mini: {"control": {}, "cap2_s1_tp1": {}})
    assert m.verify("EURGBP", 30000, True) == 0


# --- window edge: both extremes and the age of the open basket (T-213) --------

def test_edge_metrics_separate_closed_income_from_the_terminal_basket():
    ec = _load("edge_columns")
    cycles = [{"profit": 100.0, "closed": True, "close_time": "2025-01-05T00:00", "open_time": "2025-01-01T00:00"},
              {"profit": -25000.0, "closed": False, "close_time": None, "open_time": "2022-06-07T00:00"}]
    e = ec.edge_metrics({"net_profit_liquidation": -24900.0}, cycles, "2026-07-15")
    assert e["closed"] == 100.0 and e["terminal"] == -25000.0
    assert e["age_days"] > 1400, "корзина с июня 2022 должна читаться как четырёхлетний висяк"
    assert ec.verdict_word(True, False) == "зависит от среза"


# --- passport judge: stop_out is a dict on dispatcher cards (05.09) ------------

def test_judge_reads_stop_out_outcome_not_dict_truthiness(monkeypatch):
    """Dispatcher cards carry stop_out = {"outcome": {"stopped_out": false}};
    the first judge treated the dict as True and refused every result card
    on finite_deposit - the whole T-214 re-selection would have judged 150
    cards as stopped out."""
    cj = _load("champion_judge")
    monkeypatch.setattr(cj, "max_excursion_date", lambda *a, **k: "2023-01-01")
    card = {"window": ["2022-06-01", "2026-07-15"],
            "worker_flags": ["--reference-deposit", "90000", "--enable-swap", "--enable-commission"],
            "config": {},
            "payload": {"stop_out": {"outcome": {"stopped_out": False}}, "metrics": {"net_profit_liquidation": 1.0},
                        "cycles": [{"direction": 1, "profit": 1.0, "closed": True, "close_time": "2023-01-02T00:00",
                                    "open_time": "2023-01-01T00:00", "lifetime_hours": 24.0, "levels": 1}]}}
    cert = cj.judge_card(card, "EURGBP", card_ref="test")
    assert cert["criteria"]["finite_deposit"]["ok"], cert["criteria"]["finite_deposit"]
    card["payload"]["stop_out"] = {"outcome": {"stopped_out": True}}
    cert = cj.judge_card(card, "EURGBP", card_ref="test")
    assert not cert["criteria"]["finite_deposit"]["ok"]


# --- the verdict table: paired, decomposed, with trades (T-216 p.4, 05.09) ----

def _vt_rows():
    cyc = [{"profit": 100.0, "closed": True, "close_time": "2025-01-05T00:00", "open_time": "2025-01-01T00:00"}]
    ctrl = {"net_profit_liquidation": 1000.0, "equity_max_drawdown": -500.0, "trades": 100}
    arm = {"net_profit_liquidation": 1100.0, "equity_max_drawdown": -450.0, "trades": 130}
    return [("control", ctrl, cyc), ("lever", arm, cyc)]


def test_verdict_table_prints_the_paired_count():
    vt = _load("verdict_table")
    out = vt.render(_vt_rows(), "2026-07-15", 100000.0)
    assert "ПАРНЫЙ СЧЁТ" in out and "выиграло в обеих крайностях" in out


def test_verdict_table_decomposes_income_and_floor():
    vt = _load("verdict_table")
    out = vt.render(_vt_rows(), "2026-07-15", 100000.0)
    assert "d доход" in out and "d пол" in out
    assert "+100 (+10.0%)" in out and "-50 (-10.0%)" in out


def test_verdict_table_carries_the_trades_column():
    vt = _load("verdict_table")
    out = vt.render(_vt_rows(), "2026-07-15", 100000.0)
    assert "сделок" in out
    assert " 130 " in out and " 100" in out


def test_verdict_table_marks_a_stopped_out_arm_whose_floor_is_inflated():
    """T-481 (28.09): after a truncated stop-out the engine floor counts the breach loss twice (25 737 against
    9 866 of the real drawdown on one card) - a stopped-out arm is marked, not printed as a clean floor, even
    when its inflated floor stays below the deposit."""
    vt = _load("verdict_table")
    rows = _vt_rows()
    name, arm, cyc = rows[1]
    arm = dict(arm, stop_out={"outcome": {"stopped_out": True}, "combined_equity_usd": 133.75})
    out = vt.render([rows[0], (name, arm, cyc)], "2026-07-15", 100000.0)
    assert "СТОП-АУТ (пол движка завышен, T-481)" in out
    clean = vt.render(_vt_rows(), "2026-07-15", 100000.0)
    assert "T-481" not in clean


# --- Ask the source that MUST answer (rule of 2026-08-17, T-091) ---------------
def test_the_five_addresses_story_is_pinned_in_the_chronicle():
    """The principle has no linter - its enforcer is this pin: the incident that
    paid for it (five wrong addresses, T-091) and the four failure shapes stay
    written where every session can read them, and the prediction-before-run
    corollary stays named."""
    txt = io.open(os.path.join(ROOT, "docs", "CLAUDE_CHRONICLE.md"), encoding="utf-8").read()
    assert "FIVE wrong addresses" in txt
    for shape in ("An ABSENCE read as proof", "A DERIVED number treated as measured",
                  "An INSTRUMENT answering a different question", "a MATCHING number read as the same input"):
        assert shape in txt, shape
    assert "write the prediction down BEFORE the run" in txt
    # 14.09.2026: та же форма ТРИЖДЫ ЗА ДЕНЬ, и каждый случай стоил машинного времени.
    # Приколачиваем числа, а не пересказ: без них урок через месяц читается как общее
    # место, а он про конкретные цифры, которые были под рукой и не были спрошены.
    for number in ("cap 5 200 MB against a real", "2% CPU", "moved it to 91%",
                   "2.7-3.1 to 1", "3.4 GB", "ZERO results in ten minutes",
                   "workers 30-40"):
        assert number in txt, number
    assert "memory.current" in txt and "compact /q" in txt, "лечение без адреса источника"


def test_unverified_marks_in_parity_name_a_task():
    """No unverified 'broker never rejects this' assumption: every UNVERIFIED mark
    in ENGINE_PARITY names its task (enforcer scripts/parity_unverified_audit.py)."""
    mod = _load("parity_unverified_audit")
    rows = mod.scan(io.open(os.path.join(ROOT, "ENGINE_PARITY.md"), encoding="utf-8").read())
    assert rows, "ENGINE_PARITY без единой отметки UNVERIFIED - проверить, что разметка не потеряна"
    orphans = [r for r in rows if not r[2]]
    assert not orphans, "UNVERIFIED без задачи: " + "; ".join("строка %d: %s" % (r[0], r[4]) for r in orphans)


# --- Champion list: red is the list LYING, not a known gap (operator, 07.09) ----
def test_status_reds_only_a_lying_champion_list(tmp_path, monkeypatch, capsys):
    cj = _load("champion_judge")
    import champions as ch
    card = tmp_path / "X_NA_NA_NA_BS_deadbeef.json"
    card.write_text("{}", encoding="utf-8")
    monkeypatch.setattr(cj, "champions", lambda: [("X", str(card))])
    monkeypatch.setattr(cj, "cert_path", lambda p: str(tmp_path / "missing.cert.json"))
    monkeypatch.setattr(ch, "effective", lambda sym: {"list": "T187", "passported": False})
    assert cj.status(True) == 0, "известная дыра без паспорта - жёлтая, не красная"
    monkeypatch.setattr(ch, "effective", lambda sym: {"list": "T215", "passported": True})
    assert cj.status(True) == 1, "паспортный по списку без паспорта на диске - ложь списка, красный"
    assert "ЛОЖЬ СПИСКА" in capsys.readouterr().out


def test_long_singleton_is_seen_by_the_feature_not_by_a_name_list():
    """T-405: t278_joint_shock ran 62 minutes at 99% of a core and run_health said "no computing runs",
    because SOLO_MARKERS was a hand-written list of four names. The rule is a feature now."""
    si = _load("solo_ident")
    sd = os.path.normcase(os.path.normpath(os.path.join(ROOT, "scripts")))
    py = sys.executable
    unknown = os.path.join(sd, "t999_never_listed.py")          # a name no list has ever seen
    assert si.verdict([py, "-X", "utf8", unknown], ROOT, 3720.0, 0.99 * 3720.0, None, sd)
    assert not si.verdict([py, "-X", "utf8", unknown], ROOT, 3720.0, 0.02 * 3720.0, 0.01, sd),         "an idle driver waiting on the farm must not block an edit"
    guard = io.open(os.path.join(SCRIPTS, "claude_hooks", "live_code_guard.py"), encoding="utf-8").read()
    health = io.open(os.path.join(SCRIPTS, "run_health.py"), encoding="utf-8").read()
    assert "solo_ident.scan(" in guard and "solo_ident.scan(" in health, "both watchers must ask the feature"

