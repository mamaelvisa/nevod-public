"""Virtual profit withdrawal ("копилка") - user spec, 2026-07-05.

Post-processes a chronological list of closed GridCycleResults (one side,
or both sides merged and sorted by close_time) rather than being wired into
GridEngine/TickGridEngine's own walk loop: neither engine currently scales
lot size off the account balance (EngineSettings.lots is a fixed constant -
currency_for_min_lot-based balance scaling, calc_lot.mqh's
calc_lot_by_balance, isn't implemented yet), so there is nothing inside the
simulation loop that actually NEEDS to see the capped balance live yet. If
balance-scaled lot sizing is added later, this ledger's running
active_balance should be fed back into the loop instead of computed after
the fact.

Mechanics, per the user's exact wording ("любое положительное увеличение
баланса... убрали в копилку" - any positive balance increase gets swept to
the piggy bank, in full, not just the amount over some buffer): a winning
close (profit > 0) sweeps its ENTIRE profit straight into withdrawn_profit;
active_balance doesn't move for a win. A losing close (profit < 0) reduces
active_balance directly - no clawback from what's already been withdrawn.
"""

from __future__ import annotations

from dataclasses import dataclass

from .orders import GridCycleResult


@dataclass
class LedgerStep:
    close_time: object
    cycle_profit: float
    active_balance: float
    withdrawn_profit: float

    @property
    def total_wealth(self) -> float:
        return self.active_balance + self.withdrawn_profit


def run_ledger(cycles: list[GridCycleResult], reference_deposit: float) -> list[LedgerStep]:
    """cycles must already be sorted by close_time and contain only closed
    cycles (filter out closed=False snapshots before calling this)."""
    active_balance = reference_deposit
    withdrawn_profit = 0.0
    steps = []

    for cycle in cycles:
        if cycle.profit > 0:
            withdrawn_profit += cycle.profit
        else:
            active_balance += cycle.profit

        steps.append(LedgerStep(
            close_time=cycle.close_time,
            cycle_profit=cycle.profit,
            active_balance=active_balance,
            withdrawn_profit=withdrawn_profit,
        ))

    return steps


def run_withdrawal(cycles: list, reference_deposit: float) -> list[LedgerStep]:
    """PROFIT WITHDRAWAL, keeping working capital at the STARTING level.

    Operator, 2026-09-22, verbatim: "при выводе баланс должен оставаться
    одним и тем же, стартовым" - on withdrawal the balance must stay the
    same, the starting one.

    WHY THIS EXISTS NEXT TO run_ledger() AND NOT INSTEAD OF IT. run_ledger
    implements a DIFFERENT thing: every win leaves the account for good and
    every loss stays, so the balance is monotonically non-increasing and can
    never return to the deposit. That is confiscation of winnings, not
    withdrawal of profit, and nobody trades that way. It stays because it is
    a legitimate pessimistic bound - and because a run was already judged
    with it (T-411, 2026-09-21: eleven legs of eleven "died" at their own
    floor; the model was wrong and that conclusion was withdrawn).

    THE RULE HERE: after each closed cycle the balance is topped back to the
    deposit whenever it exceeds it, and the excess is what you take out. A
    loss is NOT compensated - it stays to be worked off by later wins before
    anything is withdrawn again. So

        active_balance = min(deposit, active_balance + profit)

    and the balance lives in [deposit - worst_underwater, deposit].

    A CONSEQUENCE WORTH KNOWING: the underwater depth does NOT depend on the
    deposit, so the capital a leg needs under withdrawal is a closed formula
    rather than a fixed point - see scripts/t411_ledger_floor.py.
    """
    active_balance = float(reference_deposit)
    withdrawn_profit = 0.0
    steps = []

    for cycle in cycles:
        active_balance += cycle.profit
        if active_balance > reference_deposit:
            withdrawn_profit += active_balance - reference_deposit
            active_balance = float(reference_deposit)

        steps.append(LedgerStep(
            close_time=cycle.close_time,
            cycle_profit=cycle.profit,
            active_balance=active_balance,
            withdrawn_profit=withdrawn_profit,
        ))

    return steps
