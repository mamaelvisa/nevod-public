# -*- coding: utf-8 -*-
"""Route-level tests for gui/server.py - the trial GUI backend (2026-07-12).
Isolated from the real run_catalog/ and run_catalog/_queue via monkeypatched
module globals (CATALOG_BASE / DEFAULT_QUEUE_DIR), so this suite never
touches project data or the real task queue. Each route is a thin wrapper
around an already-tested library function - these tests check the HTTP
plumbing (status codes, JSON shape, path-traversal rejection), not the
underlying logic itself (covered by catalog/query.py's, manager/
queue_store.py's, notes.py's own test files)."""
from __future__ import annotations

import json
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from gui import server
from python_bridge.catalog import RunCatalog


from conftest import requires_data          # noqa: E402  (T-174)

pytestmark = requires_data("catalog")

@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(server, "CATALOG_BASE", str(tmp_path / "run_catalog"))
    monkeypatch.setattr(server, "DEFAULT_QUEUE_DIR", str(tmp_path / "queue"))
    os.makedirs(server.CATALOG_BASE, exist_ok=True)
    monkeypatch.setattr(server.notes_lib, "DEFAULT_NOTES_PATH", str(tmp_path / "notes.json"))
    server.app.config["TESTING"] = True
    with server.app.test_client() as c:
        yield c


@pytest.fixture
def seeded_catalog(client):
    """Creates one real run card in a "DEMO" catalog under the isolated
    CATALOG_BASE, via the actual RunCatalog.create_run() - not a fabricated
    JSON file, so the row shape matches what a real campaign would produce."""
    path = os.path.join(server.CATALOG_BASE, "DEMO")
    os.makedirs(path, exist_ok=True)
    catalog = RunCatalog(path)
    run_id = catalog.create_run(
        symbol="EURUSD", direction="BS",
        config={"grid_step_base_pips": 30, "max_lot_base": 1.0},
    )
    catalog.add_test_result(
        run_id, engine="python", period=("2025-01-01", "2025-06-01"),
        metrics={"net_profit": 500.0, "equity_max_drawdown": 100.0,
                 "equity_recovery_factor": 5.0, "trades": 42},
    )
    # add_test_result() spreads metrics directly onto the test_runs entry
    # (tested_at/engine/period + every metrics key as its own field) - no
    # nested "metrics" key, confirmed by reading a real created doc.
    catalog.close()
    return run_id


def test_list_catalogs_empty_before_any_created(client):
    resp = client.get("/api/catalogs")
    assert resp.status_code == 200
    assert resp.get_json() == []


def test_list_catalogs_reports_seeded_one(client, seeded_catalog):
    resp = client.get("/api/catalogs")
    names = [c["name"] for c in resp.get_json()]
    assert names == ["DEMO"]


def test_list_catalogs_excludes_directories_with_no_real_run_docs(client, seeded_catalog):
    # real bug (2026-07-12): a directory can hold OTHER scripts' JSON
    # output (bench results, ADX A/B comparisons, a .set manifest, ...)
    # that shares the run_catalog/<name>/ convention but has neither
    # kind=="run" nor a run_id - counting those as "cards" advertised a
    # catalog Картотека could never actually show any rows for
    foreign_dir = os.path.join(server.CATALOG_BASE, "BENCH_XAU_GRID")
    os.makedirs(foreign_dir, exist_ok=True)
    with open(os.path.join(foreign_dir, "bench_result.json"), "w", encoding="utf-8") as f:
        json.dump({"bench": True, "grid_step": 20, "closed_profit": 123.0}, f)

    resp = client.get("/api/catalogs")
    names = [c["name"] for c in resp.get_json()]
    assert "DEMO" in names
    assert "BENCH_XAU_GRID" not in names


def test_list_catalogs_reflects_the_sqlite_registry_not_raw_json_count(client):
    # list_catalogs() counts via RunCatalog.all_runs() (the SAME source
    # catalog_cards() reads), not a raw *.json scan - a manually-copied
    # JSON file needs rebuild_index() to become visible, same as
    # store.py's own rebuild_index() docstring documents ("Use after
    # manually editing/copying .json files in") - this IS what makes the
    # count trustworthy (it can never advertise a card Картотека won't
    # actually show), verified end to end via rebuild_index() itself.
    legacy_dir = os.path.join(server.CATALOG_BASE, "LEGACY")
    os.makedirs(legacy_dir, exist_ok=True)
    with open(os.path.join(legacy_dir, "legacy_run.json"), "w", encoding="utf-8") as f:
        json.dump({"run_id": "abc12345", "symbol": "EURUSD", "direction": "BS",
                    "config": {}, "param_hash": "x", "created_at": "2025-01-01T00:00:00+00:00"}, f)

    resp = client.get("/api/catalogs")
    assert not any(c["name"] == "LEGACY" for c in resp.get_json())

    catalog = RunCatalog(legacy_dir)
    catalog.rebuild_index()
    catalog.close()

    resp2 = client.get("/api/catalogs")
    entry = next(c for c in resp2.get_json() if c["name"] == "LEGACY")
    assert entry["cards"] == 1


def test_catalog_cards_returns_the_seeded_run(client, seeded_catalog):
    resp = client.get("/api/catalog/DEMO/cards")
    assert resp.status_code == 200
    rows = resp.get_json()
    assert len(rows) == 1
    assert rows[0]["run_id"] == seeded_catalog
    assert rows[0]["symbol"] == "EURUSD"


def test_catalog_cards_carries_latest_metrics(client, seeded_catalog):
    # real bug fixed 2026-07-12 ("Картотека... все колонки пустые") -
    # catalog_cards() previously returned config-only rows with no metrics
    # at all, even for the DEFAULT visible columns (recovery_factor/
    # equity_dd/trades)
    resp = client.get("/api/catalog/DEMO/cards")
    row = resp.get_json()[0]
    assert row["recovery_factor"] == pytest.approx(5.0)
    assert row["profit"] == pytest.approx(500.0)
    assert row["equity_dd"] == pytest.approx(100.0)
    assert row["trades"] == 42


def test_catalog_cards_exposes_worker_nick_as_user(client, monkeypatch):
    # real bug fixed 2026-07-12 ("ник не отображается") - browse mode's
    # "user" column was hardcoded blank in app.js regardless of data.
    # create_run()'s nick comes from provenance.seal()'s OWN internal
    # load_worker_identity() call, not server.py's imported reference (that
    # one is only used by /personal_pending's nick filter) - patch the
    # provenance module directly so the doc actually gets sealed with it.
    from python_bridge import provenance as P
    monkeypatch.setattr(P, "load_worker_identity",
                        lambda *a, **kw: {"nick": "badsanta", "worker_id": "x", "key": "00" * 32})
    path = os.path.join(server.CATALOG_BASE, "DEMO")
    os.makedirs(path, exist_ok=True)
    catalog = RunCatalog(path)
    run_id = catalog.create_run(symbol="EURUSD", direction="BS", config={"grid_step_base_pips": 30})
    catalog.close()

    resp = client.get("/api/catalog/DEMO/cards")
    row = next(r for r in resp.get_json() if r["run_id"] == run_id)
    assert row["user"] == "badsanta"
    assert "worker_nick" not in row


def test_catalog_cards_carries_profit_factor_expected_payoff_z_score(client):
    # second, narrower instance of the same bug class (user follow-up
    # 2026-07-12: "данные неполные, начиная колонки profit factor пусто") -
    # report.compute_metrics() always computes these, they just never made
    # it into the test_runs SQL columns
    path = os.path.join(server.CATALOG_BASE, "DEMO")
    os.makedirs(path, exist_ok=True)
    catalog = RunCatalog(path)
    run_id = catalog.create_run(symbol="EURUSD", direction="BS", config={"grid_step_base_pips": 30})
    catalog.add_test_result(
        run_id, engine="python", period=("2025-01-01", "2025-06-01"),
        metrics={"net_profit": 500.0, "profit_factor": 1.85, "expected_payoff": 11.9, "z_score": 0.42},
    )
    catalog.close()

    resp = client.get("/api/catalog/DEMO/cards")
    row = next(r for r in resp.get_json() if r["run_id"] == run_id)
    assert row["profit_factor"] == pytest.approx(1.85)
    assert row["expected_payoff"] == pytest.approx(11.9)
    assert row["z_score"] == pytest.approx(0.42)


def test_catalog_cards_latest_metrics_picks_most_recent_test_run(client, seeded_catalog):
    path = os.path.join(server.CATALOG_BASE, "DEMO")
    catalog = RunCatalog(path)
    catalog.add_test_result(
        seeded_catalog, engine="python", period=("2025-07-01", "2025-12-01"),
        metrics={"net_profit": 999.0, "equity_max_drawdown": 50.0,
                 "equity_recovery_factor": 9.9, "trades": 7},
    )
    catalog.close()

    resp = client.get("/api/catalog/DEMO/cards")
    row = resp.get_json()[0]
    assert row["recovery_factor"] == pytest.approx(9.9)
    assert row["profit"] == pytest.approx(999.0)
    assert row["trades"] == 7


def test_catalog_cards_metrics_null_when_no_test_runs(client):
    path = os.path.join(server.CATALOG_BASE, "DEMO")
    os.makedirs(path, exist_ok=True)
    catalog = RunCatalog(path)
    catalog.create_run(symbol="EURUSD", direction="BS", config={"grid_step_base_pips": 30})
    catalog.close()

    resp = client.get("/api/catalog/DEMO/cards")
    row = resp.get_json()[0]
    assert row["recovery_factor"] is None
    assert row["trades"] is None


def test_catalog_cards_carries_standard_flags(client, seeded_catalog):
    resp = client.get("/api/catalog/DEMO/cards")
    row = resp.get_json()[0]
    # seeded_catalog's test_run has no deposit/ledger_sweep -> counts as the
    # $10k/no-piggy default, missing infinite-balance/piggy-bank
    assert row["has_no_piggy_bank"] == 1
    assert row["has_infinite_balance"] == 0
    assert row["has_piggy_bank"] == 0
    assert row["standard_complete"] is False


def test_catalog_cards_excludes_personal_by_default(client, seeded_catalog):
    path = os.path.join(server.CATALOG_BASE, "DEMO")
    catalog = RunCatalog(path)
    personal_id = catalog.create_run(symbol="EURUSD", direction="BS",
                                      config={"grid_step_base_pips": 30}, visibility="personal")
    catalog.close()

    resp = client.get("/api/catalog/DEMO/cards")
    run_ids = [r["run_id"] for r in resp.get_json()]
    assert seeded_catalog in run_ids
    assert personal_id not in run_ids

    resp2 = client.get("/api/catalog/DEMO/cards?include_personal=1")
    run_ids2 = [r["run_id"] for r in resp2.get_json()]
    assert personal_id in run_ids2


def test_personal_pending_lists_personal_cards_for_current_nick(client, monkeypatch):
    monkeypatch.setattr(server, "load_worker_identity", lambda: {"nick": "badsanta"})
    path = os.path.join(server.CATALOG_BASE, "DEMO")
    os.makedirs(path, exist_ok=True)
    catalog = RunCatalog(path)
    run_id = catalog.create_run(symbol="EURUSD", direction="BS",
                                 config={"grid_step_base_pips": 30}, visibility="personal")
    catalog.add_test_result(run_id, engine="python", period=("2025-01-01", "2025-06-01"),
                             metrics={"equity_recovery_factor": 1.5}, deposit=10000.0, ledger_sweep=False)
    catalog.close()

    resp = client.get("/api/catalog/DEMO/personal_pending")
    assert resp.status_code == 200
    rows = resp.get_json()
    assert len(rows) == 1
    assert rows[0]["run_id"] == run_id
    assert rows[0]["complete"] is False
    assert rows[0]["has_no_piggy_bank"] is True


def test_promote_sets_visibility_to_catalog(client):
    path = os.path.join(server.CATALOG_BASE, "DEMO")
    os.makedirs(path, exist_ok=True)
    catalog = RunCatalog(path)
    run_id = catalog.create_run(symbol="EURUSD", direction="BS",
                                 config={"grid_step_base_pips": 30}, visibility="personal")
    catalog.close()

    resp = client.post(f"/api/catalog/DEMO/card/{run_id}/promote")
    assert resp.status_code == 200
    assert resp.get_json()["visibility"] == "catalog"

    cards = client.get("/api/catalog/DEMO/cards").get_json()
    assert any(r["run_id"] == run_id for r in cards)


def test_catalog_card_detail_has_test_runs(client, seeded_catalog):
    resp = client.get(f"/api/catalog/DEMO/card/{seeded_catalog}")
    doc = resp.get_json()
    assert doc["run_id"] == seeded_catalog
    assert len(doc["test_runs"]) == 1
    assert doc["test_runs"][0]["net_profit"] == 500.0


def test_catalog_card_detail_missing_run_id_is_404(client, seeded_catalog):
    resp = client.get("/api/catalog/DEMO/card/does-not-exist")
    assert resp.status_code == 404


def test_catalog_path_rejects_traversal(client):
    # A forward-slash traversal never reaches _catalog_path() at all -
    # Werkzeug's <name> converter doesn't match a segment containing a (raw
    # or %2f-encoded) "/", so that 404s at the routing layer. The real gap
    # _catalog_path() guards on Windows: a BACKSLASH is not a URL path
    # separator, so "..\\..\\secrets" survives routing as one opaque
    # segment and only os.path.normpath()/startswith() catches it -
    # confirmed by hitting the route directly (see module docstring intent).
    resp = client.get("/api/catalog/..%5C..%5Csecrets/cards")
    assert resp.status_code == 400


def test_query_matches_seeded_run_and_reports_a_gap(client, seeded_catalog):
    body = {"requests": [
        {"symbol": "EURUSD", "date_from": "2025-01-01", "date_to": "2025-06-01"},
        {"symbol": "GBPUSD", "date_from": "2020-01-01", "date_to": "2020-02-01"},
    ]}
    resp = client.post("/api/catalog/DEMO/query", json=body)
    rows = resp.get_json()
    statuses = sorted(r["status"] for r in rows)
    assert statuses == ["not_tested", "ok"]


def test_gap_to_ticket_enqueues_real_tickets(client, seeded_catalog):
    query_resp = client.post("/api/catalog/DEMO/query", json={"requests": [
        {"symbol": "GBPUSD", "date_from": "2020-01-01", "date_to": "2020-02-01"},
    ]})
    gap_row = query_resp.get_json()[0]
    assert gap_row["status"] == "not_tested"

    resp = client.post("/api/catalog/DEMO/gap_to_ticket", json={"row": gap_row, "n_trials": 10})
    tickets = resp.get_json()
    assert [t["type"] for t in tickets] == ["fetch_ticks", "campaign"]

    listed = client.get("/api/queue/list").get_json()
    assert len(listed) == 2


def test_queue_add_status_and_cancel_roundtrip(client):
    add_resp = client.post("/api/queue", json={"type": "cmd", "args": {"cmd": "echo hi"}})
    ticket = add_resp.get_json()
    assert ticket["state"] == "queued"

    status = client.get("/api/queue").get_json()
    assert status["counts"]["queued"] == 1

    cancel_resp = client.post(f"/api/queue/{ticket['id']}/cancel")
    assert cancel_resp.get_json()["state"] == "cancelled"


def test_queue_unknown_action_is_rejected(client):
    add_resp = client.post("/api/queue", json={"type": "cmd", "args": {"cmd": "echo hi"}})
    ticket_id = add_resp.get_json()["id"]
    resp = client.post(f"/api/queue/{ticket_id}/not-a-real-action")
    assert resp.status_code == 400


def test_notes_add_get_list_delete_roundtrip(client):
    add_resp = client.post("/api/notes/some-run-id", json={"text": "worth revisiting"})
    assert add_resp.get_json()["text"] == "worth revisiting"

    get_resp = client.get("/api/notes/some-run-id")
    assert get_resp.get_json()["text"] == "worth revisiting"

    list_resp = client.get("/api/notes")
    assert "some-run-id" in list_resp.get_json()

    delete_resp = client.delete("/api/notes/some-run-id")
    assert delete_resp.get_json()["deleted"] is True

    missing_resp = client.get("/api/notes/some-run-id")
    assert missing_resp.status_code == 404


def test_hypothesis_create_list_get_close_roundtrip(client, seeded_catalog):
    create_resp = client.post("/api/catalog/DEMO/hypotheses", json={"title": "step 30 beats 20"})
    hid = create_resp.get_json()["hypothesis_id"]

    listed = client.get("/api/catalog/DEMO/hypotheses").get_json()
    assert len(listed) == 1

    doc = client.get(f"/api/catalog/DEMO/hypotheses/{hid}").get_json()
    assert doc["status"] == "open"

    close_resp = client.post(f"/api/catalog/DEMO/hypotheses/{hid}/close", json={"verdict": "confirmed"})
    assert close_resp.get_json()["ok"] is True
    doc2 = client.get(f"/api/catalog/DEMO/hypotheses/{hid}").get_json()
    assert doc2["status"] == "closed"


def test_scenario_create_list_get_roundtrip(client, seeded_catalog):
    create_resp = client.post("/api/catalog/DEMO/scenarios", json={
        "title": "burnin EURUSD", "symbol": "EURUSD",
        "date_from": "2025-01-01", "date_to": "2025-06-01",
    })
    assert create_resp.status_code == 200
    sid = create_resp.get_json()["scenario_id"]

    listed = client.get("/api/catalog/DEMO/scenarios").get_json()
    assert len(listed) == 1

    doc = client.get(f"/api/catalog/DEMO/scenarios/{sid}").get_json()
    assert doc["symbol"] == "EURUSD"


def test_scenario_launch_enqueues_a_campaign_ticket(client, seeded_catalog):
    create_resp = client.post("/api/catalog/DEMO/scenarios", json={
        "title": "burnin EURUSD", "symbol": "EURUSD",
        "date_from": "2025-01-01", "date_to": "2025-06-01", "n_trials": 5,
    })
    sid = create_resp.get_json()["scenario_id"]

    launch_resp = client.post(f"/api/catalog/DEMO/scenarios/{sid}/launch")
    ticket = launch_resp.get_json()
    assert ticket["type"] == "campaign"
    assert ticket["args"]["symbol"] == "EURUSD"
    assert ticket["args"]["n_trials"] == 5


def _second_run(symbol="XAUUSD", direction="B"):
    """A second real run card in the shared "DEMO" catalog (different
    symbol from seeded_catalog's own EURUSD run) - the minimal viable
    basket needs >= 2 legs."""
    path = os.path.join(server.CATALOG_BASE, "DEMO")
    catalog = RunCatalog(path)
    run_id = catalog.create_run(
        symbol=symbol, direction=direction,
        config={"grid_step_base_pips": 40, "max_lot_base": 2.0},
    )
    catalog.close()
    return run_id


def test_basket_create_list_get_roundtrip(client, seeded_catalog):
    xau_id = _second_run()
    create_resp = client.post("/api/catalog/DEMO/baskets", json={
        "basket_name": "eur+xau", "run_ids": [seeded_catalog, xau_id],
    })
    assert create_resp.status_code == 200
    bid = create_resp.get_json()["id"]

    listed = client.get("/api/catalog/DEMO/baskets").get_json()
    assert len(listed["baskets"]) == 1
    assert listed["baskets"][0]["basket_id"] == bid

    doc = client.get(f"/api/catalog/DEMO/baskets/{bid}").get_json()
    assert doc["name"] == "eur+xau"
    assert {leg["run_id"] for leg in doc["legs"]} == {seeded_catalog, xau_id}
    assert doc["last_analysis"] is None
    assert doc["reopt_history"] == []


def test_basket_create_rejects_unknown_run_id(client, seeded_catalog):
    resp = client.post("/api/catalog/DEMO/baskets", json={
        "basket_name": "bad", "run_ids": [seeded_catalog, "nope-not-real"],
    })
    assert resp.status_code == 400
    assert "nope-not-real" in resp.get_json()["error"]


def test_basket_get_404_for_unknown_id(client, seeded_catalog):
    resp = client.get("/api/catalog/DEMO/baskets/nonexistent")
    assert resp.status_code == 404


def test_basket_delete(client, seeded_catalog):
    xau_id = _second_run()
    bid = client.post("/api/catalog/DEMO/baskets", json={
        "basket_name": "temp", "run_ids": [seeded_catalog, xau_id],
    }).get_json()["id"]

    del_resp = client.delete(f"/api/catalog/DEMO/baskets/{bid}")
    assert del_resp.get_json()["ok"] is True

    missing = client.get(f"/api/catalog/DEMO/baskets/{bid}")
    assert missing.status_code == 404

    listed = client.get("/api/catalog/DEMO/baskets").get_json()
    assert listed["baskets"] == []


def test_basket_analyze_enqueues_a_basket_analyze_ticket(client, seeded_catalog):
    xau_id = _second_run()
    bid = client.post("/api/catalog/DEMO/baskets", json={
        "basket_name": "to analyze", "run_ids": [seeded_catalog, xau_id],
    }).get_json()["id"]

    resp = client.post(f"/api/catalog/DEMO/baskets/{bid}/analyze")
    assert resp.status_code == 200
    assert "ticket_id" in resp.get_json()

    listed = client.get("/api/queue/list").get_json()
    assert len(listed) == 1
    assert listed[0]["type"] == "basket_analyze"
    assert listed[0]["args"]["basket_id"] == bid
    assert listed[0]["args"]["catalog_dir"] == os.path.join(server.CATALOG_BASE, "DEMO")


def test_basket_analyze_404_for_unknown_basket(client, seeded_catalog):
    resp = client.post("/api/catalog/DEMO/baskets/nonexistent/analyze")
    assert resp.status_code == 400  # not-found KeyError -> _err's default code


def test_basket_reopt_enqueues_a_basket_reopt_ticket(client, seeded_catalog):
    xau_id = _second_run()
    bid = client.post("/api/catalog/DEMO/baskets", json={
        "basket_name": "to reopt", "run_ids": [seeded_catalog, xau_id],
    }).get_json()["id"]

    resp = client.post(f"/api/catalog/DEMO/baskets/{bid}/reopt", json={
        "leg_run_id": xau_id, "n_trials": 15,
    })
    assert resp.status_code == 200
    assert "ticket_id" in resp.get_json()

    listed = client.get("/api/queue/list").get_json()
    assert len(listed) == 1
    assert listed[0]["type"] == "basket_reopt"
    assert listed[0]["args"]["leg_run_id"] == xau_id
    assert listed[0]["args"]["n_trials"] == 15


def test_basket_reopt_defaults_leg_run_id_null_and_n_trials(client, seeded_catalog):
    xau_id = _second_run()
    bid = client.post("/api/catalog/DEMO/baskets", json={
        "basket_name": "auto reopt", "run_ids": [seeded_catalog, xau_id],
    }).get_json()["id"]

    resp = client.post(f"/api/catalog/DEMO/baskets/{bid}/reopt", json={})
    ticket = resp.get_json()
    assert "ticket_id" in ticket

    listed = client.get("/api/queue/list").get_json()
    assert listed[0]["args"]["leg_run_id"] is None
    assert listed[0]["args"]["n_trials"] == 30


def _make_cycle(close_time, profit, closed=True):
    return {"direction": "buy", "levels": 1, "open_time": close_time,
            "close_time": close_time if closed else None,
            "lifetime_hours": 1.0, "profit": profit, "closed": closed, "close_reason": "tp"}


def test_curve_balance_reconstructed_from_persisted_cycles(client, seeded_catalog):
    path = os.path.join(server.CATALOG_BASE, "DEMO")
    catalog = RunCatalog(path)
    catalog.add_test_result(
        seeded_catalog, engine="python", period=("2025-01-01", "2025-01-05"),
        metrics={
            "net_profit": 150.0,
            "cycles": [
                _make_cycle("2025-01-02T00:00:00", 100.0),
                _make_cycle("2025-01-03T00:00:00", -30.0),
                _make_cycle("2025-01-04T00:00:00", 80.0),
                _make_cycle("2025-01-04T12:00:00", None, closed=False),  # open, no close_time - skipped
            ],
        },
    )
    catalog.close()

    resp = client.get(f"/api/catalog/DEMO/card/{seeded_catalog}/curve?kind=balance")
    assert resp.status_code == 200
    body = resp.get_json()
    assert body["kind"] == "balance"
    values = [p["v"] for p in body["points"]]
    # starting deposit, then cumulative: +100, +100-30=70, +70+80=150 on top of 10000
    assert values == [10000.0, 10100.0, 10070.0, 10150.0]


def test_curve_equity_combines_balance_and_floating(client, seeded_catalog):
    path = os.path.join(server.CATALOG_BASE, "DEMO")
    catalog = RunCatalog(path)
    catalog.add_test_result(
        seeded_catalog, engine="python", period=("2025-01-01", "2025-01-03"),
        metrics={
            "net_profit": 100.0,
            "cycles": [_make_cycle("2025-01-02T00:00:00", 100.0)],
            "hourly_curves": {
                "long": {"hour_epoch": [1735776000], "floating_min": [-10.0],
                         "floating_max": [40.0], "floating_close": [40.0], "margin_close": [0.0]},
                "short": {"hour_epoch": [1735776000], "floating_min": [-5.0],
                          "floating_max": [0.0], "floating_close": [-5.0], "margin_close": [0.0]},
            },
        },
    )
    catalog.close()

    resp = client.get(f"/api/catalog/DEMO/card/{seeded_catalog}/curve?kind=equity")
    assert resp.status_code == 200
    body = resp.get_json()
    assert body["kind"] == "equity"
    # 2025-01-02T00:00:00Z == epoch 1735776000: balance at that point (10000,
    # the cycle closes at the SAME instant so ffill picks it up) + 40 - 5
    last_point = body["points"][-1]
    assert last_point["v"] == 10135.0


def test_curve_404_when_no_cycles_ever_persisted(client, seeded_catalog):
    # seeded_catalog's own add_test_result (in the fixture) never included
    # cycles - the plain metrics-only path real MT5-verified/legacy cards use.
    resp = client.get(f"/api/catalog/DEMO/card/{seeded_catalog}/curve?kind=balance")
    assert resp.status_code == 404
    assert "error" in resp.get_json()


def test_curve_rejects_unknown_kind(client, seeded_catalog):
    resp = client.get(f"/api/catalog/DEMO/card/{seeded_catalog}/curve?kind=nonsense")
    assert resp.status_code == 400


def test_params_endpoint_returns_full_tunable_field_catalog(client):
    from python_bridge.config import TUNABLE_FIELDS
    from python_bridge.search_space import _ARCHIVED_FIELDS
    resp = client.get("/api/params?symbol=EURUSD")
    assert resp.status_code == 200
    rows = resp.get_json()
    # ADX fields are archived from the picker (task #20) - the endpoint mirrors
    # param_catalog, so it serves TUNABLE_FIELDS minus the archived set.
    assert len(rows) == len(TUNABLE_FIELDS) - len(_ARCHIVED_FIELDS)
    assert not ({r["field"] for r in rows} & set(_ARCHIVED_FIELDS))
    assert all(r["lo"] is not None or r["choices"] is not None for r in rows)


def test_params_endpoint_defaults_symbol_when_omitted(client):
    resp = client.get("/api/params")
    assert resp.status_code == 200
    assert len(resp.get_json()) > 0


def test_stats_endpoint_counts_real_seeded_card(client, seeded_catalog):
    resp = client.get("/api/catalog/DEMO/stats")
    assert resp.status_code == 200
    body = resp.get_json()
    assert body["total_cards"] == 1
    # seeded_catalog's own test_run has recovery_factor=5.0 (not <=0) - not red ocean
    assert body["red_ocean_approx"] == 0
    # seeded_catalog's test_run carries no deposit/ledger_sweep - counts as
    # the $10k/no-piggy default but missing piggy-bank/infinite-balance passes
    assert body["piggy_bank_incomplete"] == 1
    assert body["unlimited_balance_incomplete"] == 1
    assert "note" in body


def test_stats_endpoint_counts_red_ocean_card(client, seeded_catalog):
    path = os.path.join(server.CATALOG_BASE, "DEMO")
    catalog = RunCatalog(path)
    blown_id = catalog.create_run(symbol="EURUSD", direction="BS", config={"grid_step_base_pips": 30})
    catalog.add_test_result(blown_id, engine="python", period=("2025-01-01", "2025-06-01"),
                             metrics={"net_profit": -9000.0, "equity_recovery_factor": -1.2})
    catalog.close()

    resp = client.get("/api/catalog/DEMO/stats")
    body = resp.get_json()
    assert body["total_cards"] == 2
    assert body["red_ocean_approx"] == 1


def test_compat_incompatible_by_default_adx_gate(client, seeded_catalog):
    # seeded_catalog's config dict never sets use_adx_gate OR vol_ratio_min/
    # max - the dataclass defaults (True / 0.5,3.0) apply, BOTH of which are
    # real incompatibilities (task #62/#96 follow-up, 2026-07-18), not a bug.
    resp = client.get(f"/api/catalog/DEMO/card/{seeded_catalog}/compat")
    assert resp.status_code == 200
    body = resp.get_json()
    assert body["compatible"] is False
    assert len(body["reasons"]) == 2


def test_compat_compatible_when_adx_gate_off(client):
    path = os.path.join(server.CATALOG_BASE, "DEMO")
    catalog = RunCatalog(path)
    run_id = catalog.create_run(symbol="EURUSD", direction="BS",
                                 config={"grid_step_base_pips": 30, "use_adx_gate": False,
                                         "vol_ratio_min": 1.0, "vol_ratio_max": 1.0})
    catalog.close()

    resp = client.get(f"/api/catalog/DEMO/card/{run_id}/compat")
    body = resp.get_json()
    assert body["compatible"] is True
    assert body["reasons"] == []


def test_catalog_cards_carries_real_mt5_compatible_flag(client, seeded_catalog):
    # task #62/#96 follow-up (2026-07-18): closes the "batch check doesn't
    # exist yet" gap - browse-mode rows now carry a REAL per-row verdict
    # (gui/server.py::_with_compat_flags), not the old permanent "—" stub.
    # seeded_catalog's config never sets use_adx_gate/vol_ratio_min/max -
    # dataclass defaults apply, genuinely incompatible.
    resp = client.get("/api/catalog/DEMO/cards")
    row = resp.get_json()[0]
    assert row["mt5_compatible"] is False
    assert "ADX" in row["mt5_compat_reasons"]
    assert "vol_ratio" in row["mt5_compat_reasons"]


def test_catalog_cards_marks_static_mode_card_compatible(client):
    path = os.path.join(server.CATALOG_BASE, "DEMO")
    catalog = RunCatalog(path)
    catalog.create_run(symbol="EURUSD", direction="BS",
                        config={"grid_step_base_pips": 30, "use_adx_gate": False,
                                "vol_ratio_min": 1.0, "vol_ratio_max": 1.0})
    catalog.close()

    resp = client.get("/api/catalog/DEMO/cards")
    row = resp.get_json()[0]
    assert row["mt5_compatible"] is True
    assert row["mt5_compat_reasons"] == ""


def test_export_set_refuses_incompatible_card_with_409(client, seeded_catalog):
    resp = client.get(f"/api/catalog/DEMO/card/{seeded_catalog}/export/set")
    assert resp.status_code == 409
    assert "reasons" in resp.get_json()


def test_export_set_succeeds_for_compatible_card(client):
    path = os.path.join(server.CATALOG_BASE, "DEMO")
    catalog = RunCatalog(path)
    run_id = catalog.create_run(symbol="EURUSD", direction="BS",
                                 config={"grid_step_base_pips": 30, "use_adx_gate": False,
                                         "vol_ratio_min": 1.0, "vol_ratio_max": 1.0})
    catalog.close()

    resp = client.get(f"/api/catalog/DEMO/card/{run_id}/export/set")
    assert resp.status_code == 200
    assert resp.mimetype == "text/plain"
    assert "GridStep" in resp.get_data(as_text=True)
    assert "attachment" in resp.headers.get("Content-Disposition", "")


def test_export_nevod_returns_symbol_plus_config(client, seeded_catalog):
    resp = client.get(f"/api/catalog/DEMO/card/{seeded_catalog}/export/nevod")
    assert resp.status_code == 200
    body = resp.get_json()
    assert body["symbol"] == "EURUSD"
    assert body["grid_step_base_pips"] == 30


def test_report_html_embeds_a_real_chart_fetch_and_metrics(client, seeded_catalog):
    resp = client.get(f"/api/catalog/DEMO/card/{seeded_catalog}/report.html")
    assert resp.status_code == 200
    assert resp.mimetype == "text/html"
    text = resp.get_data(as_text=True)
    assert "NevodChart" in text
    assert seeded_catalog in text
    assert "net_profit" in text


def test_report_html_shows_both_engines_and_a_comparison_after_mt5_verify(client, seeded_catalog):
    # Regression test (2026-07-12): report.html used to show only the
    # OVERALL-latest test_run - adding an engine="mt5" entry (what
    # verify_catalog_run.py now does) silently hid the engine="python" one.
    path = os.path.join(server.CATALOG_BASE, "DEMO")
    catalog = RunCatalog(path)
    catalog.add_test_result(seeded_catalog, engine="mt5", period=("2025-01-01", "2025-06-01"),
                             metrics={"net_profit": 480.0, "recovery_factor": 4.5})
    catalog.close()

    resp = client.get(f"/api/catalog/DEMO/card/{seeded_catalog}/report.html")
    text = resp.get_data(as_text=True)
    assert "engine=python" in text
    assert "engine=mt5" in text
    assert "Сверка Nevod" in text
    # seeded_catalog's python net_profit is 500.0, mt5's is 480.0 above -
    # a real, computed discrepancy, not a placeholder string.
    assert "-4.00%" in text


class _FakeAccountInfo:
    company = "BrokerR Ltd"
    server = "BrokerR-ECN"


class _FakeSymbolInfo:
    def __init__(self, name):
        self.name = name
        self.digits = 5
        self.spread = 12
        self.trade_contract_size = 100000.0
        self.volume_min = 0.01
        self.volume_max = 500.0
        self.volume_step = 0.01
        self.swap_long = 0.3
        self.swap_short = -7.1
        self.currency_base = "EUR"
        self.currency_profit = "USD"
        self.description = "Euro vs US Dollar"


class _FakeMT5Module:
    def initialize(self):
        return True

    def account_info(self):
        return _FakeAccountInfo()

    def symbols_get(self):
        return [_FakeSymbolInfo("EURUSD"), _FakeSymbolInfo("GBPUSD")]

    def shutdown(self):
        pass

    def last_error(self):
        return (0, "no error")


def test_mt5_detect_formats_broker_and_symbols_from_a_real_connection(client, monkeypatch):
    import sys
    monkeypatch.setitem(sys.modules, "MetaTrader5", _FakeMT5Module())
    resp = client.get("/api/mt5/detect")
    assert resp.status_code == 200
    body = resp.get_json()
    assert body["broker"] == "BrokerR Ltd (BrokerR-ECN)"
    assert len(body["symbols"]) == 2
    assert body["symbols"][0]["symbol"] == "EURUSD"
    assert body["symbols"][0]["contract_size"] == 100000.0


def test_mt5_detect_503_when_terminal_unreachable(client, monkeypatch):
    import sys

    class _UnreachableMT5:
        def initialize(self):
            return False

        def last_error(self):
            return (-1, "IPC initialize failed")

    monkeypatch.setitem(sys.modules, "MetaTrader5", _UnreachableMT5())
    resp = client.get("/api/mt5/detect")
    assert resp.status_code == 503
    assert "error" in resp.get_json()
