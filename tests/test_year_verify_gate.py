"""The campaign's pre-dispatch gate (B5, 2026-07-21).

Triaging the 88-job sweep found three community sets (AUDCAD_s5,
NZDCAD_s4/s5) recorded as python FAILURES, indistinguishable from a real
crash. They carry MultLevel3 with MultLevel2=0, which the real EA's
defines.mqh rejects at OnInit:

    valid_inte ( S_MultLevel3,
                 S_MultLevel3 == 0
                 || ( S_MultLevel2 > 0
                      && S_MultLevel3 > S_MultLevel2
                      && S_MultLevel3 <= S_MaxOpenOrders ) )   (:531-535)

- which is why MT5 has no result for them either. Our validate() was
faithful; what was wrong is that the campaign discovered this by crashing a
worker instead of screening before dispatch.

The gate must reject exactly what the worker would have rejected and
nothing more: a config that merely runs SLOWLY (the op_stop timeouts in the
same sweep) has to pass, or the sweep would silently lose real jobs.
"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import year_verify_campaign as yv  # noqa: E402


def _payload(**overrides):
    cfg = {
        "max_open_orders_base_buy": 15, "max_open_orders_base_sell": 15,
        "mult_start_base_buy": 3, "mult_start_base_sell": 3,
        "__symbol__": "AUDCAD",
        "__date_from__": "2024-07-01", "__date_to__": "2025-07-01",
    }
    cfg.update(overrides)
    return cfg


def test_gate_rejects_level3_without_an_active_level2():
    why = yv._gate_reject_reason(_payload(
        multi_lots_level3_base_buy=14, multi_lots_level2_start_base_buy=0))
    assert why is not None
    assert why.startswith("validate:")
    assert "multi_lots_level3_base_buy" in why


def test_gate_clears_the_same_tier_when_level2_is_active():
    assert yv._gate_reject_reason(_payload(
        multi_lots_level2_start_base_buy=5,
        multi_lots_level3_base_buy=8)) is None


def test_gate_clears_a_plain_config():
    assert yv._gate_reject_reason(_payload()) is None


def test_viability_screen_failure_never_drops_a_job(monkeypatch):
    """The screen is an optimisation. If it blows up (missing ticks, bad
    price) the sweep must run the jobs, not silently lose them - the failure
    mode that would quietly shrink a verification sample."""
    def _boom(*a, **kw):
        raise RuntimeError("no ticks for this window")

    import python_bridge.loadtest.survivor_rounds as sr
    monkeypatch.setattr(sr, "viability_pregate", _boom)
    jobs = {"AUDCAD_s0": _payload(), "AUDCAD_s1": _payload()}
    man = {"date_from": "2024-07-01", "date_to": "2025-07-01", "grace_days": 5}
    assert yv._viability_reject(jobs, man) == {}


def test_viability_drops_only_certified_deaths(monkeypatch):
    """An op_stop SURVIVAL verdict is advisory and must not drop the job -
    proven in the field: NZDUSD_s0 cleared this screen while its MT5 pass
    shows the account wiped. Only pregate's certified drops are honoured,
    and each carries its certificate."""
    def _fake(sym_jobs, sym, *a, **kw):
        keys = sorted(sym_jobs)
        return ({keys[-1]: sym_jobs[keys[-1]]},
                {keys[0]: "buy side dies: worst adverse run 900p >= death distance 700p"})

    import python_bridge.loadtest.survivor_rounds as sr
    monkeypatch.setattr(sr, "viability_pregate", _fake)
    jobs = {"AUDCAD_s0": _payload(), "AUDCAD_s1": _payload()}
    man = {"date_from": "2024-07-01", "date_to": "2025-07-01", "grace_days": 5}
    out = yv._viability_reject(jobs, man)
    assert list(out) == ["AUDCAD_s0"]
    assert out["AUDCAD_s0"].startswith("viability: ")
    assert "death distance" in out["AUDCAD_s0"]


def test_gate_does_not_reject_on_deposit_or_viability():
    """Only the worker's own validate() may run here. A gate that also
    screened deposit/viability would drop jobs that DO produce a number -
    the sweep's whole point."""
    report_gates = []

    cfg = _payload()
    import dataclasses

    from python_bridge.config import SupervisorConfig
    from python_bridge import pretester_gates

    names = {f.name for f in dataclasses.fields(SupervisorConfig)}
    kw = {k: v for k, v in cfg.items() if k in names}
    kw["symbol"] = cfg["__symbol__"]
    rep = pretester_gates.screen_config(SupervisorConfig(**kw), cfg["__symbol__"],
                                        check_deposit=False)
    report_gates = [(g.gate, g.ran) for g in rep.results]
    assert ("deposit", False) in report_gates      # skipped, not passed
    assert ("viability", False) in report_gates
    assert rep.accepted


# --- the comparison estimator (2026-07-21 bug hunt) -------------------------
# The worker computes metrics on the STOP-OUT-TRUNCATED run but saves the
# FULL cycle list in the payload. Summing that list resurrects a liquidated
# account, which is what produced the sweep's -468% and +3760% "gaps".

def _payload_with_stopout():
    """11 real cycles ending in a forced -8883 close, then post-liquidation
    fiction the payload still carries."""
    cycles = [{"profit": 5.0, "closed": True} for _ in range(10)]
    cycles.append({"profit": -8883.31, "closed": True})
    cycles += [{"profit": 200.0, "closed": True} for _ in range(176)]
    return {"cycles": cycles,
            "metrics": {"trades": 11, "net_profit": -8833.31,
                        "net_profit_liquidation": -8833.31,
                        "open_cycle_floating": 0}}


def test_comparison_uses_the_engines_liquidation_number():
    p = _payload_with_stopout()
    got = yv._py_liquidation(p)
    assert got == -8833.31
    # the fiction this replaced: summing the payload turns a wiped account
    # into a large PROFIT - opposite sign, not merely a different magnitude
    naive = sum(c["profit"] for c in p["cycles"])
    assert naive > 0 > got


def test_post_liquidation_cycles_are_counted():
    assert yv._post_liquidation_cycles(_payload_with_stopout()) == 176


def test_no_stopout_means_no_post_liquidation_tail():
    p = {"cycles": [{"profit": 7.0, "closed": True} for _ in range(40)],
         "metrics": {"trades": 40, "net_profit": 280.0,
                     "net_profit_liquidation": 280.0}}
    assert yv._post_liquidation_cycles(p) == 0
    assert yv._py_liquidation(p) == 280.0


def test_falls_back_to_cycle_sum_without_metrics():
    """A payload predating the metrics block must still produce a number."""
    p = {"cycles": [{"profit": 10.0, "closed": True},
                    {"profit": -3.0, "closed": False}]}
    assert yv._py_liquidation(p) == 7.0
    assert yv._post_liquidation_cycles(p) == 0
