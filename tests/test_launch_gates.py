# -*- coding: utf-8 -*-
"""Пусковые ворота Т38 (капитальный пол) и Т41 (скрининг трендовости) на
приёмке тикета менеджера.

Чистый слой (floor_gate/screen_gate/check_ticket) проверяется на
РУКОПИСНЫХ входах - ни каталога, ни очереди, ни фермы. Отдельно
проверяется главное свойство безопасности: пять живых драйверов
walk_forward достают id тикета из STDOUT (`stdout.strip().split()[1]`),
поэтому весь вывод ворот обязан идти в STDERR, а по умолчанию ворота
только предупреждают.
"""

import json
import os
import subprocess
import sys
import time

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from python_bridge.manager import launch_gates as G

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
NOW = 1_754_900_000.0          # фиксированное "сейчас" для тестов свежести


def _floor(v=35041.0, source="кривые T42_XAUUSD_1M, 8 фолд(ов)"):
    return {"floor": v, "source": source, "kind": "curves"}


def _verdict(ok=True, ts=NOW, median=4.30, worst=7.26, why=None):
    return {"symbol": "AUDCAD", "ts": ts, "ok": ok, "median_run": median,
            "worst_run": worst, "threshold": 6.63, "baseline": 5.10,
            "ceiling": 1.3, "why": why, "source": "leg_pipeline.stage_screen"}


# ---------------------------------------------------------------------------
# Т38: пол капитала
# ---------------------------------------------------------------------------

def test_floor_deposit_above_floor_passes():
    v = G.floor_gate("AUDCAD", 10_000.0, _floor(1219.0))
    assert v.ok and v.kind == G.OK and not v.blocks
    assert "1 219" in v.message and "10 000" in v.message


def test_floor_deposit_below_floor_refuses_and_names_both_numbers():
    v = G.floor_gate("XAUUSD", 10_000.0, _floor(35041.0))
    assert v.blocks and v.kind == G.REFUSE
    assert "10 000" in v.message and "35 041" in v.message
    assert "T42_XAUUSD_1M" in v.message          # источник данных назван
    assert "--below-floor-ack" in v.message
    assert v.detail["deposit"] == 10_000.0 and v.detail["floor"] == 35041.0


def test_floor_equal_to_deposit_is_not_a_refusal():
    # граница включительно: депозит РОВНО на полу не блокируется
    assert G.floor_gate("EURCAD", 6225.0, _floor(6225.0)).ok


def test_floor_no_data_fails_closed():
    v = G.floor_gate("NEWSYM", 10_000.0, None)
    assert v.blocks and v.kind == G.NO_DATA
    assert "не гадают" in v.message and "--below-floor-ack" in v.message


def test_floor_ack_with_reason_overrides_and_is_recorded():
    v = G.floor_gate("XAUUSD", 10_000.0, _floor(),
                     below_floor_ack="проба формы лестницы Т48, деньги не в счёт")
    assert v.ok and v.kind == G.ACK
    assert v.detail["below_floor_ack"].startswith("проба формы")
    assert "35 041" in v.message                 # причина не прячет числа


def test_floor_ack_without_reason_is_not_an_override():
    for empty in ("", "   "):
        v = G.floor_gate("XAUUSD", 10_000.0, _floor(), below_floor_ack=empty)
        assert v.blocks, empty
        assert "БЕЗ ПРИЧИНЫ" in v.message


def test_floor_ack_does_not_help_when_there_is_no_objection():
    v = G.floor_gate("AUDCAD", 10_000.0, _floor(1219.0), below_floor_ack="")
    assert v.ok and v.kind == G.OK


def test_floor_unlimited_deposit_ticket_passes_any_floor():
    dep, src = G.ticket_deposit({"unlimited_deposit": True, "deposit": 10_000})
    assert dep == G.UNLIMITED_DEPOSIT and "езлимит" in src
    assert G.floor_gate("XAUUSD", dep, _floor(312_000.0)).ok


def test_ticket_deposit_falls_back_to_optimizer_default():
    assert G.ticket_deposit({}) == (10_000.0, "умолчание оптимизатора "
                                              "(--deposit 10000)")
    assert G.ticket_deposit({"deposit": 250_000})[0] == 250_000.0


def test_unreadable_deposit_never_raises(monkeypatch):
    dep, src = G.ticket_deposit({"deposit": "десять тысяч"})
    assert dep == 10_000.0 and "нечитаем" in src
    monkeypatch.setattr(G, "estimate_floor", lambda *a, **k: _floor(1219.0))
    monkeypatch.setattr(G, "load_verdict", lambda *a, **k: _verdict())
    v = G.check_ticket("campaign", {"symbol": "AUDCAD", "deposit": {"а": 1}},
                       now=NOW)
    assert [x.kind for x in v] == [G.OK, G.OK]


# ---------------------------------------------------------------------------
# Т41: скрининг трендовости
# ---------------------------------------------------------------------------

def test_screen_fresh_pass():
    v = G.screen_gate("AUDCAD", _verdict(), now=NOW + 5 * G.DAY)
    assert v.ok and v.kind == G.OK and "4.3" in v.message


def test_screen_missing_refuses_with_exact_command():
    v = G.screen_gate("GBPNZD", None, now=NOW)
    assert v.blocks and v.kind == G.NO_DATA
    assert "python -m python_bridge.manager screen GBPNZD" in v.message
    assert "--screen-now" in v.message           # дешёвый путь предложен


def test_screen_stale_refuses_with_age_and_ceiling():
    v = G.screen_gate("AUDCAD", _verdict(), now=NOW + 45 * G.DAY,
                      max_age_days=30)
    assert v.blocks and v.kind == G.NO_DATA
    assert "45.0 дн." in v.message and "30 дн." in v.message
    assert "python -m python_bridge.manager screen AUDCAD" in v.message
    assert v.detail["age_days"] == pytest.approx(45.0)


def test_screen_freshness_is_configurable():
    old = _verdict()
    assert G.screen_gate("AUDCAD", old, now=NOW + 45 * G.DAY,
                         max_age_days=60).ok
    assert G.screen_gate("AUDCAD", old, now=NOW + 8 * G.DAY,
                         max_age_days=7).blocks


def test_screen_failed_names_the_number_and_the_threshold():
    v = G.screen_gate("XAUUSD", dict(_verdict(ok=False, median=12.75,
                                              worst=33.41), symbol="XAUUSD"),
                      now=NOW)
    assert v.blocks and v.kind == G.REFUSE
    assert "12.75" in v.message and "6.63" in v.message
    assert "5.1" in v.message and "1.3" in v.message   # BASELINE_RUN x потолок
    assert "--skip-screen" in v.message


def test_screen_uncomputable_is_no_data_not_failure():
    # "нет H1" - это НЕ вердикт о непригодности символа
    v = G.screen_gate("ZZZFAKE", _verdict(ok=False, median=None, worst=None,
                                          why="нет H1 - дозакачать"), now=NOW)
    assert v.blocks and v.kind == G.NO_DATA
    assert "нет H1" in v.message


def test_screen_skip_with_reason_overrides_and_is_recorded():
    v = G.screen_gate("XAUUSD", _verdict(ok=False, median=12.75), now=NOW,
                      skip_screen="Т42: золото гоняем сознательно, вопрос пола")
    assert v.ok and v.kind == G.ACK
    assert v.detail["skip_screen"].startswith("Т42")
    assert "12.75" in v.message


def test_screen_skip_without_reason_is_not_an_override():
    v = G.screen_gate("XAUUSD", None, now=NOW, skip_screen="  ")
    assert v.blocks and "БЕЗ ПРИЧИНЫ" in v.message


def test_verdict_without_ts_is_treated_as_unknown_age():
    v = G.screen_gate("AUDCAD", dict(_verdict(), ts=None), now=NOW)
    assert v.blocks and v.kind == G.NO_DATA


# ---------------------------------------------------------------------------
# режим ворот и оформление
# ---------------------------------------------------------------------------

def test_enforcing_only_on_exact_value():
    assert G.enforcing({"NEVOD_GATES": "enforce"})
    assert G.enforcing({"NEVOD_GATES": " ENFORCE "})
    for val in ({}, {"NEVOD_GATES": ""}, {"NEVOD_GATES": "warn"},
                {"NEVOD_GATES": "1"}, {"NEVOD_GATES": "true"}):
        assert not G.enforcing(val), val


def test_screen_max_age_env_override_and_garbage():
    assert G.screen_max_age_days({}) == 30.0
    assert G.screen_max_age_days({"NEVOD_SCREEN_MAX_AGE_DAYS": "7"}) == 7.0
    assert G.screen_max_age_days({"NEVOD_SCREEN_MAX_AGE_DAYS": "ы"}) == 30.0
    assert G.screen_max_age_days({"NEVOD_SCREEN_MAX_AGE_DAYS": "-3"}) == 30.0


def test_format_lines_says_warn_only_by_default():
    v = [G.floor_gate("XAUUSD", 10_000.0, _floor())]
    warn = G.format_lines(v, enforce=False)
    assert warn[0].startswith("[ВОРОТА Т38 пол] ОТКАЗ:")
    assert "тикет всё равно поставлен в очередь" in warn[-1]
    hard = G.format_lines(v, enforce=True)
    assert "НЕ поставлен в очередь" in hard[-1]


def test_format_lines_silent_tail_when_nothing_blocks():
    lines = G.format_lines([G.floor_gate("AUDCAD", 10_000.0, _floor(1219.0))],
                           enforce=True)
    assert len(lines) == 1 and lines[0].startswith("[ВОРОТА Т38 пол] OK:")


def test_gate_record_carries_mode_and_reasons():
    v = [G.floor_gate("XAUUSD", 10_000.0, _floor(), below_floor_ack="камикадзе осознанно"),
         G.screen_gate("XAUUSD", None, now=NOW, skip_screen="золото Т42")]
    rec = G.gate_record(v, enforce=False)
    assert rec["mode"] == "warn"
    assert rec["below_floor_ack"] == "камикадзе осознанно"
    assert rec["skip_screen"] == "золото Т42"
    assert [x["gate"] for x in rec["verdicts"]] == [G.FLOOR_GATE, G.SCREEN_GATE]
    json.dumps(rec, ensure_ascii=False)          # тикет должен сериализоваться


# ---------------------------------------------------------------------------
# оркестрация: не-кампании, fail-open, fail-closed
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("ttype", ["bench", "verify_mt5", "py_verify", "extend",
                                   "fetch_ticks", "recompute", "cmd",
                                   "complete_card", "slow_verify"])
def test_non_campaign_types_are_never_gated(ttype, monkeypatch):
    def boom(*a, **k):                       # ворота даже не должны считать
        raise AssertionError("ворота тронули не-кампанию")
    monkeypatch.setattr(G, "estimate_floor", boom)
    monkeypatch.setattr(G, "load_verdict", boom)
    assert G.check_ticket(ttype, {"symbol": "XAUUSD", "deposit": 10}) == []


def test_campaign_without_symbol_is_not_gated(monkeypatch):
    monkeypatch.setattr(G, "estimate_floor",
                        lambda *a, **k: (_ for _ in ()).throw(AssertionError()))
    assert G.check_ticket("campaign", {"deposit": 10_000}) == []


def test_gate_exception_fails_open(monkeypatch):
    def boom(*a, **k):
        raise RuntimeError("кривая с дыркой")
    monkeypatch.setattr(G, "estimate_floor", boom)
    monkeypatch.setattr(G, "load_verdict", boom)
    v = G.check_ticket("campaign", {"symbol": "XAUUSD", "deposit": 10_000},
                       now=NOW)
    assert len(v) == 2
    assert all(x.ok and x.kind == G.ERROR and not x.blocks for x in v)
    assert all("fail-open" in x.message and "кривая с дыркой" in x.message
               for x in v)


def test_no_data_fails_closed(monkeypatch):
    monkeypatch.setattr(G, "estimate_floor", lambda *a, **k: None)
    monkeypatch.setattr(G, "load_verdict", lambda *a, **k: None)
    v = G.check_ticket("campaign", {"symbol": "NEWSYM", "n_trials": 35},
                       now=NOW)
    assert [x.kind for x in v] == [G.NO_DATA, G.NO_DATA]
    assert all(x.blocks for x in v)
    # депозит взят по умолчанию оптимизатора и это сказано вслух
    assert v[0].detail["deposit_source"].startswith("умолчание")


def test_the_motivating_failure_gold_at_10k(monkeypatch):
    """Мотивирующий провал Т38/Т41 целиком: золото на $10k при поле $312k
    и проваленном скрининге - оба ворот отказывают, с флагами проходит."""
    monkeypatch.setattr(G, "estimate_floor",
                        lambda *a, **k: _floor(312_000.0, "карточка XAUUSD (xau_phase1)"))
    monkeypatch.setattr(G, "load_verdict",
                        lambda *a, **k: dict(_verdict(ok=False, median=12.75,
                                                      worst=33.41),
                                             symbol="XAUUSD"))
    args = {"symbol": "XAUUSD", "deposit": 10_000, "n_trials": 35}
    v = G.check_ticket("campaign", args, now=NOW)
    assert [x.kind for x in v] == [G.REFUSE, G.REFUSE]
    assert "312 000" in v[0].message and "12.75" in v[1].message

    ok = G.check_ticket("campaign", args, now=NOW,
                        below_floor_ack="Т48: форма лестницы, не деньги",
                        skip_screen="золото гоняем сознательно (Т42)")
    assert all(x.ok and x.kind == G.ACK for x in ok)


def test_screen_now_uses_the_computed_verdict(monkeypatch, tmp_path):
    called = {}

    def fake_screen(symbol, now=None, store_path=None):
        called["symbol"] = symbol
        return _verdict(ok=True, ts=now or NOW)

    monkeypatch.setattr(G, "estimate_floor", lambda *a, **k: _floor(1219.0))
    monkeypatch.setattr(G, "screen_symbol", fake_screen)
    monkeypatch.setattr(G, "load_verdict",
                        lambda *a, **k: (_ for _ in ()).throw(AssertionError()))
    v = G.check_ticket("campaign", {"symbol": "AUDCAD", "deposit": 10_000},
                       screen_now=True, now=NOW,
                       store_path=str(tmp_path / "verdicts.json"))
    assert called["symbol"] == "AUDCAD"
    assert all(x.ok for x in v)


# ---------------------------------------------------------------------------
# хранилище вердиктов и реальный вызов stage_screen
# ---------------------------------------------------------------------------

def test_verdict_store_roundtrip(tmp_path):
    store = str(tmp_path / "verdicts.json")
    assert G.load_verdict("AUDCAD", store) is None
    G.save_verdict(_verdict(), store)
    G.save_verdict(dict(_verdict(ok=False), symbol="XAUUSD"), store)
    assert G.load_verdict("audcad", store)["median_run"] == 4.30
    assert G.load_verdict("XAUUSD", store)["ok"] is False
    assert set(json.load(open(store, encoding="utf-8"))) == {"AUDCAD", "XAUUSD"}


def test_broken_store_reads_as_empty_not_as_crash(tmp_path):
    store = tmp_path / "verdicts.json"
    store.write_text("{половина фай", encoding="utf-8")
    assert G.load_verdicts(str(store)) == {}
    assert G.load_verdict("AUDCAD", str(store)) is None


def test_screen_symbol_imports_the_real_threshold(tmp_path):
    """Порог берётся ИЗ leg_pipeline (5.10 x 1.3), а не копируется сюда;
    символ без H1 даёт "нет данных", а не приговор о непригодности."""
    store = str(tmp_path / "verdicts.json")
    rec = G.screen_symbol("ZZZFAKE", now=NOW, store_path=store)
    assert rec["threshold"] == 6.63 and rec["baseline"] == 5.10
    assert rec["ok"] is False and rec["median_run"] is None
    assert G.load_verdict("ZZZFAKE", store)["ts"] == NOW
    v = G.screen_gate("ZZZFAKE", rec, now=NOW)
    assert v.kind == G.NO_DATA


# ---------------------------------------------------------------------------
# CLI: stdout остаётся чистым (иначе драйверы walk_forward получат мусор)
# ---------------------------------------------------------------------------

def _run_add(tmp_path, env_extra=None, extra_args=()):
    env = dict(os.environ, PYTHONIOENCODING="utf-8")
    env.update(env_extra or {})
    argv = [sys.executable, "-X", "utf8", "-m", "python_bridge.manager",
            "--queue-dir", str(tmp_path), "add", "campaign", "--args",
            json.dumps({"symbol": "ZZZFAKE", "date_from": "2025-01-01",
                        "date_to": "2025-06-01", "n_trials": 2,
                        "catalog_dir": "run_catalog/TEST_GATES",
                        "deposit": 10_000}),
            *extra_args]
    return subprocess.run(argv, capture_output=True, text=True, cwd=ROOT,
                          env=env, timeout=300, encoding="utf-8")


def test_cli_warn_only_keeps_stdout_parseable_by_walk_forward(tmp_path):
    r = _run_add(tmp_path)
    assert r.returncode == 0, r.stderr
    # ТОЧНО так драйвер достаёт id (scripts/walk_forward.py:330)
    assert "queued" in r.stdout
    tid = r.stdout.strip().split()[1]
    assert os.path.exists(tmp_path / f"{tid}.json")
    assert len(r.stdout.strip().splitlines()) == 1
    assert "[ВОРОТА" in r.stderr and "нет данных" in r.stderr
    assert "тикет всё равно поставлен в очередь" in r.stderr
    saved = json.load(open(tmp_path / f"{tid}.json", encoding="utf-8"))
    assert saved["args"]["launch_gates"]["mode"] == "warn"
    assert len(saved["args"]["launch_gates"]["verdicts"]) == 2


def test_cli_enforce_refuses_and_writes_no_ticket(tmp_path):
    r = _run_add(tmp_path, {"NEVOD_GATES": "enforce"})
    assert r.returncode == 2
    assert r.stdout.strip() == ""
    assert "НЕ поставлен в очередь" in r.stderr
    assert not [p for p in os.listdir(tmp_path) if p.endswith(".json")]


def test_cli_enforce_with_both_acks_enqueues_and_records_reasons(tmp_path):
    r = _run_add(tmp_path, {"NEVOD_GATES": "enforce"},
                 ("--below-floor-ack", "нет кривых у нового символа, депозит согласован",
                  "--skip-screen", "скрининг руками 11.08, вердикт не записан"))
    assert r.returncode == 0, r.stderr
    tid = r.stdout.strip().split()[1]
    saved = json.load(open(tmp_path / f"{tid}.json", encoding="utf-8"))
    rec = saved["args"]["launch_gates"]
    assert rec["mode"] == "enforce"
    assert rec["below_floor_ack"].startswith("нет кривых")
    assert rec["skip_screen"].startswith("скрининг руками")


def test_cli_ack_without_reason_still_refuses_under_enforce(tmp_path):
    r = _run_add(tmp_path, {"NEVOD_GATES": "enforce"},
                 ("--below-floor-ack", "", "--skip-screen", ""))
    assert r.returncode == 2
    assert "БЕЗ ПРИЧИНЫ" in r.stderr
    assert not [p for p in os.listdir(tmp_path) if p.endswith(".json")]


def test_cli_non_campaign_ticket_is_untouched_under_enforce(tmp_path):
    env = dict(os.environ, PYTHONIOENCODING="utf-8", NEVOD_GATES="enforce")
    argv = [sys.executable, "-X", "utf8", "-m", "python_bridge.manager",
            "--queue-dir", str(tmp_path), "add", "bench", "--args",
            json.dumps({"shards": 1, "of": 1})]
    r = subprocess.run(argv, capture_output=True, text=True, cwd=ROOT,
                       env=env, timeout=300, encoding="utf-8")
    assert r.returncode == 0 and "queued" in r.stdout
    assert "[ВОРОТА" not in r.stderr
    tid = r.stdout.strip().split()[1]
    saved = json.load(open(tmp_path / f"{tid}.json", encoding="utf-8"))
    assert "launch_gates" not in saved["args"]


# --- min-folds guard on the floor source (added by review, 2026-08-11) -----

def test_thin_run_is_not_preferred_over_a_ten_fold_one(monkeypatch):
    """A floor is a TAIL statistic: one fold is one quarter, and the run
    that missed the bad quarter quotes a floor that was never tested.
    Live catch: a one-fold T40 arm offered EURCAD $880 while its ten-fold
    sibling said ~$2500."""
    from python_bridge.manager import launch_gates as G

    curves = {"THIN": {"w1": {"fmin": [-100.0], "margin": None}},
              "FAT": {f"w{i}": {"fmin": [-2000.0], "margin": None}
                      for i in range(10)}}
    monkeypatch.setattr(G, "symbol_runs", lambda s, root=None: ["THIN", "FAT"])
    monkeypatch.setattr(G, "_import_root", lambda: None)
    import scripts.capital_floor as cf
    monkeypatch.setattr(cf, "load_leg_curves", lambda root, run: curves[run])

    est = G.floor_from_curves("EURCAD")
    assert est["run"] == "FAT" and est["folds"] == 10
    assert not est.get("thin")


def test_thin_run_is_used_when_nothing_else_exists_but_says_so(monkeypatch):
    from python_bridge.manager import launch_gates as G

    curves = {"THIN": {"w1": {"fmin": [-100.0], "margin": None}}}
    monkeypatch.setattr(G, "symbol_runs", lambda s, root=None: ["THIN"])
    monkeypatch.setattr(G, "_import_root", lambda: None)
    import scripts.capital_floor as cf
    monkeypatch.setattr(cf, "load_leg_curves", lambda root, run: curves[run])

    est = G.floor_from_curves("EURCAD")
    assert est["thin"] is True
    assert "ТОНКАЯ" in est["source"]


def test_min_folds_threshold_is_a_quarter_year_of_evidence():
    from python_bridge.manager.launch_gates import MIN_FOLDS_FOR_FLOOR
    assert MIN_FOLDS_FOR_FLOOR >= 3
