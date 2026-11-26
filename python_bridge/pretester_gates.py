# -*- coding: utf-8 -*-
"""Unified pre-tester gate pipeline (2026-07-20, user request).

Before a set ever reaches the tick simulator it must clear a chain of cheap
gates, each of which can reject it with an explicit reason - instead of the
gates being scattered across set_converter / config.validate / search_space
/ deposit_sizing and applied ad-hoc by each caller. One entry point, one
ordered pipeline, one reason log:

    import  ->  validate  ->  mt5-compat  ->  deposit  ->  viability  ->  TICKS

- import      set_converter.convert_file(strict): unknown/forked inputs,
              value-sanity ("колено 1000", negative step), enum codes, "not
              a Setka .set". (Only for the .set-file entry point.)
- validate    SupervisorConfig.validate(): the EA's own OnInit cross-field
              consistency (MultLevel2>MultStart, MaxOpenOrders bounds, guard
              consistency, intraday window ordering, ...).
- mt5-compat  search_space.setka_incompatibility_reasons(): rejects Nevod-
              only mechanisms (ADX gate / probe / vol_ratio) when the caller
              needs a genuinely MT5-identical ("эталон") run. Off by default.
- deposit     deposit_sizing.formula_floor_both_sides(): the cheap FORMULA
              floor - a deposit below it is formula-proven insufficient for
              at least one side, never worth a real run. Needs a price.
- viability   task #17 (survival-certificate + DD-cap screen) - NOT built
              yet; wired here as a pass-through slot so callers already route
              through the one pipeline and it lights up the moment #17 lands.

Each gate is sequential and SHORT-CIRCUITS on the first fatal rejection
(the report records rejected_by + that gate's full reasons). A gate that
cannot run for lack of inputs (no price -> deposit gate) is marked ran=False
and skipped, never silently treated as "passed".
"""
from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class GateResult:
    gate: str
    passed: bool
    reasons: list[str] = field(default_factory=list)
    ran: bool = True   # False = skipped (missing input / disabled), NOT a pass


@dataclass
class PretesterReport:
    accepted: bool
    rejected_by: str | None
    results: list[GateResult]
    cfg: object = None        # the built/passed SupervisorConfig (None on import failure)
    warnings: list[str] = field(default_factory=list)

    def summary(self) -> str:
        # ASCII markers only - this runs on a Windows box whose console
        # codepage (cp1251) cannot encode ✓/✗/·, and summary() is meant to
        # be printed straight to that console.
        head = ("ACCEPTED - cleared for the tick sim" if self.accepted
                else f"REJECTED at [{self.rejected_by}]")
        lines = [head]
        for r in self.results:
            if not r.ran:
                lines.append(f"  [skip] {r.gate}"
                             + (f": {r.reasons[0]}" if r.reasons else ""))
            elif r.passed:
                lines.append(f"  [ ok ] {r.gate}")
            else:
                lines.append(f"  [FAIL] {r.gate}: " + "; ".join(r.reasons))
        if self.warnings:
            lines.append("  warnings: " + "; ".join(self.warnings))
        return "\n".join(lines)


def screen_config(
    cfg,
    symbol: str | None = None,
    *,
    deposit: float | None = None,
    leverage: int = 500,
    price: float | None = None,
    pip_size: float | None = None,
    require_mt5_compatible: bool = False,
    check_deposit: bool = True,
    excursion_profile=None,
    stop_out_pct: float = 50.0,
    warnings: list[str] | None = None,
) -> PretesterReport:
    """Run an ALREADY-BUILT SupervisorConfig through validate -> mt5-compat
    -> deposit -> viability. This is the reusable core (pure python_bridge
    deps); the .set-file entry point screen_set_file() adds the import gate
    in front of it. Returns a PretesterReport with an explicit reason log.

    price: a representative symbol price for the deposit formula floor
    (margin conversion). Without it the deposit gate is SKIPPED (ran=False),
    never assumed to pass. pip_size is auto-loaded from the tick cache when
    omitted."""
    symbol = symbol or getattr(cfg, "symbol", None)
    results: list[GateResult] = []
    warns = list(warnings or [])

    # --- validate: the EA's own OnInit consistency ---
    v = cfg.validate()
    results.append(GateResult("validate", not v, list(v)))
    if v:
        return PretesterReport(False, "validate", results, cfg, warns)

    # --- mt5-compat (opt-in): reject Nevod-only mechanisms ---
    if require_mt5_compatible:
        from .search_space import setka_incompatibility_reasons
        inc = setka_incompatibility_reasons(cfg)
        results.append(GateResult("mt5-compat", not inc, list(inc)))
        if inc:
            return PretesterReport(False, "mt5-compat", results, cfg, warns)

    # --- deposit: cheap formula floor ---
    if check_deposit and deposit is not None and price is not None:
        from . import tick_cache
        from .deposit_sizing import formula_floor_both_sides
        ps = pip_size if pip_size is not None else tick_cache.load_pip_size(symbol)
        floor = formula_floor_both_sides(cfg, leverage, price, ps)
        ok = deposit >= floor
        reasons = [] if ok else [
            f"deposit ${deposit:,.0f} < formula floor ${floor:,.0f} "
            f"(formula-proven insufficient for at least one side)"]
        results.append(GateResult("deposit", ok, reasons))
        if not ok:
            return PretesterReport(False, "deposit", results, cfg, warns)
    else:
        why = ("check_deposit=False" if not check_deposit
               else "no deposit given" if deposit is None else "no price given")
        results.append(GateResult("deposit", True, [why], ran=False))

    # --- viability (#17): survival-certificate on the config's grid geometry
    # vs the symbol's cached excursion profile. Needs a profile + price +
    # deposit; skipped (never assumed pass) otherwise. A CERTIFIED death
    # rejects (the account provably liquidates on the worst historical adverse
    # run); an op_stop/inc_lot upper-bound death is ADVISORY (warns, doesn't
    # hard-reject, since the no-gap death distance may understate the real
    # depth). Survival passes. ---
    if excursion_profile is not None and price is not None and deposit is not None:
        from .loadtest.viability import screen_config as _viab
        verdict = _viab(cfg, symbol, excursion_profile, price=price,
                        deposit=deposit, leverage=leverage, stop_out_pct=stop_out_pct)
        if not verdict.survives and not verdict.advisory:
            results.append(GateResult("viability", False, [verdict.reason]))
            return PretesterReport(False, "viability", results, cfg, warns)
        results.append(GateResult("viability", True, [verdict.reason]))
        if not verdict.survives and verdict.advisory:
            warns.append("viability (advisory): " + verdict.reason)
    else:
        why = ("no excursion profile" if excursion_profile is None
               else "no price given" if price is None else "no deposit given")
        results.append(GateResult("viability", True, [why], ran=False))

    return PretesterReport(True, None, results, cfg, warns)


def screen_set_file(
    path: str,
    symbol: str,
    *,
    deposit: float | None = None,
    leverage: int = 500,
    price: float | None = None,
    pip_size: float | None = None,
    require_mt5_compatible: bool = False,
    check_deposit: bool = True,
    strict_convert: bool = True,
) -> PretesterReport:
    """Full pipeline from a .set FILE: the converter import gate first
    (unknown inputs / value-sanity / enum / not-a-Setka-set), then the built
    SupervisorConfig through screen_config(). build_supervisor_config_dict
    lives in scripts/ (the .set -> cfg mapping), so it is imported lazily
    here - the python_bridge core (screen_config) never depends on scripts."""
    from .config import SupervisorConfig
    from .set_converter import convert_file

    try:
        conv = convert_file(path, strict=strict_convert)
    except Exception as e:  # noqa: BLE001 - the converter's own reject reasons
        return PretesterReport(
            False, "import",
            [GateResult("import", False, [f"{type(e).__name__}: {e}"])],
            None, [])

    import os
    import sys
    _scripts = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts")
    if _scripts not in sys.path:
        sys.path.insert(0, _scripts)
    from pilot_community_sets import build_supervisor_config_dict

    import dataclasses
    cfg_dict = build_supervisor_config_dict(conv)
    field_names = {f.name for f in dataclasses.fields(SupervisorConfig)}
    cfg = SupervisorConfig(symbol=symbol, **{k: v for k, v in cfg_dict.items() if k in field_names})

    report = screen_config(
        cfg, symbol, deposit=deposit, leverage=leverage, price=price,
        pip_size=pip_size, require_mt5_compatible=require_mt5_compatible,
        check_deposit=check_deposit, warnings=list(conv.warnings))
    # prepend the passed import gate so the log shows the full chain
    report.results.insert(0, GateResult("import", True, []))
    return report
