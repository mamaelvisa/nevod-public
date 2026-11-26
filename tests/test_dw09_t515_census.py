# -*- coding: utf-8 -*-
"""dw-09: seeded tests of the PURE parts of scripts/t515_exposure.py (census, merge, _life, card reading)."""
import gzip
import json
import os
import random
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (ROOT, os.path.join(ROOT, "scripts")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import t515_exposure as X  # noqa: E402

pytestmark = pytest.mark.guard    # synthetic inputs, quick: runs on every commit (landed from a cloud run, 02.10)


def t(s):
    return "2020-01-01T%s.000000000" % s


def cyc(side, lv, o, c, reason, pnl=1.0, closed=True):
    return {"direction": side, "levels": lv, "open_time": o, "close_time": c, "close_reason": reason, "profit": pnl, "closed": closed}


def test_life_parses_fractions_and_pads_after_the_fraction():
    assert X._life({"open_time": t("00:00:00"), "close_time": t("00:00:02")}) == 2.0
    assert X._life({"open_time": "2020-01-01T00:00:00.5", "close_time": "2020-01-01T00:00:01.25"}) == pytest.approx(0.75)   # ".5" is padded AFTER the digit: 0.500000
    assert X._life({"open_time": "2020-01-01T00:00:00.123456789", "close_time": "2020-01-01T00:00:01.123456789"}) == pytest.approx(1.0)
    assert X._life({"open_time": t("00:00:00")}) is None                       # missing key
    assert X._life({"open_time": None, "close_time": None}) is None            # "None" does not parse
    assert X._life({"open_time": "garbage", "close_time": t("00:00:02")}) is None


def test_census_leak_and_natural_rate():
    r1 = [cyc(1, 6, t("00:00:00"), t("10:00:00"), "basket_depth", -50.0), cyc(1, 1, t("10:00:01"), t("10:00:03"), "tp", -0.1), cyc(1, 1, t("11:00:00"), t("12:00:00"), "tp", 2.0)]
    c = X.census(r1)
    assert (c["cycles"], c["after"], c["leaks"], c["short1"], c["base_n"]) == (3, 1, 1, 0, 2)
    assert c["leak_profit"] == pytest.approx(-0.1)
    assert c["reasons"] == {"basket_depth": 1, "tp": 2}
    r2 = [cyc(1, 3, t("00:00:00"), t("10:00:00"), "tp", 5.0), cyc(1, 1, t("10:00:01"), t("10:00:03"), "tp", 0.5)]
    c = X.census(r2)
    assert (c["after"], c["leaks"], c["short1"], c["base_n"]) == (0, 0, 1, 2)   # after a take profit the same shape is the natural rate


def test_census_edges_other_side_reopen_open_successor_own_reasons():
    base = cyc(1, 6, t("00:00:00"), t("10:00:00"), "basket_age", -9.0)
    other = cyc(-1, 1, t("10:00:01"), t("10:00:02"), "tp")
    c = X.census([base, other])
    assert c["after"] == 0 and c["leaks"] == 0 and c["base_n"] == 2            # the other side's short cycle is its own side's first: natural rate
    assert c["short1"] == 1
    # the same-instant reopen: successor opens exactly at the close of the depth cycle
    c = X.census([base, cyc(1, 1, t("10:00:00"), t("10:00:03"), "tp")])
    assert c["after"] == 1 and c["leaks"] == 1
    # successor ordered by open_time, not by input order
    c = X.census([cyc(1, 1, t("10:00:01"), t("10:00:03"), "tp"), base])
    assert c["after"] == 1 and c["leaks"] == 1
    # successor still open / multi-level / slow: exposed but not a leak
    for nxt in (cyc(1, 1, t("10:00:01"), None, None, 0.0, closed=False), cyc(1, 2, t("10:00:01"), t("10:00:02"), "tp"), cyc(1, 1, t("10:00:01"), t("10:10:00"), "tp")):
        c = X.census([base, nxt])
        assert c["after"] == 1 and c["leaks"] == 0
    # own reasons are not the subject; a predecessor that is still open is not "closed non-tp"
    for reason in X.OWN_REASONS:
        assert X.census([dict(base, close_reason=reason), cyc(1, 1, t("10:00:01"), t("10:00:03"), "tp")])["after"] == 0
    assert X.census([dict(base, closed=False), cyc(1, 1, t("10:00:01"), t("10:00:03"), "tp")])["after"] == 0
    # the 5 s threshold is strict
    assert X.census([base, cyc(1, 1, t("10:00:00"), t("10:00:05"), "tp")])["leaks"] == 0
    # a cycle with no open_time is dropped from its side but still counted in "cycles" and "reasons"
    c = X.census([base, {"direction": 1, "close_reason": "tp"}])
    assert c["cycles"] == 2 and c["after"] == 0 and c["base_n"] == 1 and c["reasons"]["tp"] == 1


def _distinct_open_times(raw):
    keys = [(r["direction"], r["open_time"]) for r in raw]
    return len(keys) == len(set(keys))


def test_census_counter_conservation_seeded():
    rng = random.Random(515)
    for _ in range(80):
        raw = []
        for i in range(rng.randint(0, 25)):
            o = rng.randint(0, 80000)
            ln = rng.choice([1, 2, 4, 6, 600])
            raw.append(cyc(rng.choice([1, -1]), rng.choice([1, 1, 2, 5]), t("%02d:%02d:%02d" % (o // 3600, o % 3600 // 60, o % 60)),
                           t("%02d:%02d:%02d" % ((o + ln) // 3600 % 24, (o + ln) % 3600 // 60, (o + ln) % 60)), rng.choice(["tp", "tp", "basket_depth", "basket_age", "riskoff", None]),
                           round(rng.uniform(-3, 3), 2), closed=rng.random() > 0.1))
        c = X.census(raw)
        with_open = sum(1 for r in raw if r.get("open_time"))
        assert c["after"] + c["base_n"] == with_open                            # every cycle with an open time is in exactly one bucket
        assert c["cycles"] == len(raw) == sum(c["reasons"].values())
        assert 0 <= c["leaks"] <= c["after"] and 0 <= c["short1"] <= c["base_n"]
        if _distinct_open_times(raw):                                           # input order is irrelevant when the sort key has no ties
            r2 = list(raw)
            rng.shuffle(r2)
            c2 = X.census(r2)
            for k in ("cycles", "after", "leaks", "short1", "base_n"):
                assert c2[k] == c[k]
            assert c2["leak_profit"] == pytest.approx(c["leak_profit"])


def test_merge_adds_counters_and_reason_tables_without_mutating():
    a = X.census([cyc(1, 6, t("00:00:00"), t("10:00:00"), "basket_depth", -9.0), cyc(1, 1, t("10:00:01"), t("10:00:03"), "tp", -0.1)])
    b = X.census([cyc(1, 6, t("00:00:00"), t("10:00:00"), "basket_age", -9.0), cyc(1, 1, t("10:00:01"), t("14:00:00"), "tp")])
    sa, sb = json.dumps(a, sort_keys=True), json.dumps(b, sort_keys=True)
    m = X.merge(a, b)
    assert json.dumps(a, sort_keys=True) == sa and json.dumps(b, sort_keys=True) == sb
    assert m["after"] == 2 and m["leaks"] == 1 and m["cycles"] == 4
    assert m["reasons"] == {"basket_depth": 1, "basket_age": 1, "tp": 2}
    assert X.merge(a, {})["leaks"] == a["leaks"]


def test_render_names_total_and_unreadable():
    m = X.merge(X.census([cyc(1, 6, t("00:00:00"), t("10:00:00"), "basket_depth", -9.0), cyc(1, 1, t("10:00:01"), t("10:00:03"), "tp")]), {})
    txt = X.render({"X": dict(m, cards=2), "_unreadable": 3})
    assert "basket_depth 1" in txt and "ИТОГО" in txt and "НЕ ПРОЧИТАНО карточек: 3" in txt
    assert X.render({"_unreadable": 0}).count("ИТОГО") == 0


# ------------------------------------------------------------------ cards

def _card(cycles):
    return {"config": {}, "payload": {"cycles": cycles}}


def test_card_cycles_reads_json_gz_and_plain(tmp_path):
    cycles = [{"direction": 1, "levels": 6, "open_time": t("00:00:00"), "close_time": t("10:00:00"), "profit": -5.0, "closed": True, "close_reason": "basket_depth", "extra": [1, 2]},
              {"direction": 1, "levels": 1, "open_time": t("10:00:01"), "close_time": t("10:00:03"), "profit": 0.2, "closed": True, "close_reason": "tp", "lifetime_hours": 0.0},
              "not a dict"]
    gz = tmp_path / "a.json.gz"
    with gzip.open(gz, "wt", encoding="utf-8") as f:
        json.dump(_card(cycles), f)
    raw = X.card_cycles(str(gz))
    assert len(raw) == 2 and raw[0]["close_reason"] == "basket_depth" and "extra" not in raw[0]       # only CYCLE_KEYS survive, non-dict rows dropped
    assert X.census(raw)["leaks"] == 1
    pl = tmp_path / "b.json"
    pl.write_text(json.dumps(_card(cycles)), encoding="utf-8")
    assert X.card_cycles(str(pl)) == raw
    # the twin form is found when only the other exists
    assert X.card_cycles(str(tmp_path / "a.json")) == raw
    assert X.card_cycles(str(tmp_path / "b.json.gz")) == raw


def test_card_cycles_without_cycles_or_payload(tmp_path):
    p = tmp_path / "c.json"
    p.write_text(json.dumps({"payload": {}}), encoding="utf-8")
    assert X.card_cycles(str(p)) == []
    p.write_text(json.dumps([1, 2]), encoding="utf-8")
    assert X.card_cycles(str(p)) == []
    p.write_text(json.dumps(_card([])), encoding="utf-8")
    assert X.card_cycles(str(p)) == []                                          # an empty list is "has cycles", read as empty
    with pytest.raises(Exception):
        X.card_cycles(str(tmp_path / "missing.json"))


def test_scan_counts_unreadable_cards_and_skips_empty(tmp_path, monkeypatch):
    d = tmp_path / "run_catalog" / "T999_x"
    d.mkdir(parents=True)
    good = [{"direction": 1, "levels": 1, "open_time": t("00:00:00"), "close_time": t("00:00:01"), "profit": 1.0, "closed": True, "close_reason": "tp"}]
    with gzip.open(d / "g.json.gz", "wt", encoding="utf-8") as f:
        json.dump(_card(good), f)
    (d / "bad.json").write_text("{not json", encoding="utf-8")
    (d / "empty.json").write_text(json.dumps(_card([])), encoding="utf-8")
    monkeypatch.setattr(X, "ROOT", str(tmp_path))
    monkeypatch.setattr(X, "champion_cycles", lambda: [])
    logs = []
    res = X.scan(["T999*"], log=logs.append)
    assert res["_unreadable"] == 1 and res["T999_x"]["cards"] == 1 and res["T999_x"]["cycles"] == 1
    assert any("bad.json" in str(x) for x in logs)
