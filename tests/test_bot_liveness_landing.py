# -*- coding: utf-8 -*-
"""06.10.2026: a bot on the LANDING is silent on purpose, and the health sweep must not voice it.

The operator put AUDCAD, EURUSD and AUDNZD on the landing on 27.09 (open_first_order false on both sides: the bots finish their open cycles and start no new ones, T-473/T-474).
When the last cycle of such a bot closes it holds nothing and trades nothing - and bot_liveness called it "МОЛЧИТ" at every sweep (105 log lines for one bot in a week, a voice every
six hours for three bots).  The new verdict "ПОСАДКА" is quiet, but only on a strict condition: the process is alive, BOTH sides are off, and the book was READ, is fresh and empty.
Anything less is judged like any live bot, so a real stall cannot hide behind the word.
"""
import datetime as dt
import json
import os
import subprocess
import sys

import pytest

pytestmark = pytest.mark.guard

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
sys.path.insert(0, ROOT)

import bot_liveness as BL  # noqa: E402
import health_sweep as HS  # noqa: E402

NOW = dt.datetime(2026, 10, 6, 12, 0)
OFF = {"open_first_order": False}
ON = {"open_first_order": True}
OLD_FILL = {5: (dt.datetime(2026, 9, 28, 19, 27), "AUDCAD", "L")}


def landed_cfg(tmp_path, positions=0, pendings=0, age_h=0.1, **cfg):
    (tmp_path / "history.json").write_text(json.dumps({
        "magic": 5, "dumped_at": (NOW - dt.timedelta(hours=age_h)).timestamp(),
        "book": {"positions": [{"t": i} for i in range(positions)], "pendings": [{"t": i} for i in range(pendings)]}}), encoding="utf-8")
    base = {"name": "l", "magic": 5, "state_dir": str(tmp_path), "settings_buy": OFF, "settings_sell": OFF}
    base.update(cfg)
    return base


def verdict(cfg, running=None, fills=OLD_FILL, **kw):
    return BL.judge(cfg, {"l": 500.0} if running is None else running, fills, NOW, **kw)["verdict"]


def test_a_landed_bot_with_an_empty_fresh_book_is_a_landing_not_silence(tmp_path):
    assert verdict(landed_cfg(tmp_path)) == "ПОСАДКА"
    assert verdict(landed_cfg(tmp_path), fills={}) == "ПОСАДКА"             # no fill in the journal at all


def test_the_landing_verdict_names_the_last_fill_and_the_way_to_retire(tmp_path):
    why = BL.judge(landed_cfg(tmp_path), {"l": 500.0}, OLD_FILL, NOW)["why"]
    assert "28.09 19:27" in why and "retired.flag" in why and "open_first_order=false" in why


@pytest.mark.parametrize("buy,sell", [(OFF, ON), (ON, OFF), (ON, ON), ({}, OFF), (OFF, {}), ({}, {})])
def test_a_landing_needs_both_sides_off(tmp_path, buy, sell):
    cfg = landed_cfg(tmp_path, settings_buy=buy, settings_sell=sell)
    assert BL.on_landing(cfg) is False
    assert verdict(cfg) == "МОЛЧИТ"                                           # one side may open cycles, so a silent bot is silent


def test_a_config_without_settings_is_not_a_landing(tmp_path):
    cfg = landed_cfg(tmp_path)
    del cfg["settings_buy"], cfg["settings_sell"]
    assert BL.on_landing(cfg) is False and verdict(cfg) == "МОЛЧИТ"


@pytest.mark.parametrize("positions,pendings,age_h", [(1, 0, 0.1), (0, 1, 0.1), (0, 0, 5.0), (0, 0, 1.5)])
def test_a_book_that_is_not_proven_empty_and_fresh_is_judged_like_any_live_bot(tmp_path, positions, pendings, age_h):
    assert verdict(landed_cfg(tmp_path, positions=positions, pendings=pendings, age_h=age_h)) == "МОЛЧИТ"


def test_an_unreadable_book_proves_nothing(tmp_path):
    assert verdict(landed_cfg(tmp_path, state_dir="")) == "МОЛЧИТ"
    assert BL.book_proven_empty({}) is False
    assert BL.book_proven_empty({"positions": 0, "pendings": 0, "age_h": None}) is False


def test_the_freshness_limit_is_inclusive_below_one_hour():
    assert BL.book_proven_empty({"positions": 0, "pendings": 0, "age_h": 0.99}) is True
    assert BL.book_proven_empty({"positions": 0, "pendings": 0, "age_h": BL.LANDING_BOOK_MAX_AGE_H}) is False


def test_a_dead_process_is_not_a_landing(tmp_path):
    assert verdict(landed_cfg(tmp_path), running=set()) == "УПАЛ"


def test_a_deliberate_retirement_and_a_doubled_magic_beat_the_landing(tmp_path):
    cfg = landed_cfg(tmp_path)
    assert verdict(cfg, ambiguous={5}) == "МАГИЯ ДВАЖДЫ"
    (tmp_path / "retired.flag").write_text("", encoding="utf-8")
    assert verdict(cfg) == "СНЯТ"


def test_a_landing_bot_still_holding_positions_is_never_hidden_as_abandoned_exposure(tmp_path):
    cfg = landed_cfg(tmp_path, positions=2)
    assert BL.judge(cfg, set(), OLD_FILL, NOW)["verdict"] == "БРОШЕНА"        # no process and open positions: the loudest verdict stays


def test_the_health_sweep_does_not_voice_a_landing_but_voices_a_stall(monkeypatch):
    rows = [{"bot": "live_family_robo_audcad", "verdict": "ПОСАДКА", "why": "новые циклы запрещены"},
            {"bot": "live_family_robo_eurcad", "verdict": "МОЛЧИТ", "why": "процесс жив, последняя сделка 28.09 19:27"},
            {"bot": "live_family_robo_usdjpy", "verdict": "OK", "why": "последняя сделка 06.10 08:27"}]

    class Done:
        stdout = json.dumps(rows, ensure_ascii=False)

    monkeypatch.setattr(subprocess, "run", lambda *a, **k: Done())
    problems = HS.check_bot_liveness()
    assert [p.key for p in problems] == ["bot_МОЛЧИТ:live_family_robo_eurcad"]
    assert "ПОСАДКА" in HS.BOT_QUIET_VERDICTS
    for loud in ("УПАЛ", "МОЛЧИТ", "БРОШЕНА", "МАГИЯ ДВАЖДЫ", "БЕЗ ПАСПОРТА"):
        assert loud not in HS.BOT_QUIET_VERDICTS
