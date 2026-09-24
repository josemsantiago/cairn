import pytest

from cairn.govern import (
    Budget, BudgetExceeded, BudgetGuard, KillSwitch, KillSwitchEngaged,
)


def test_step_ceiling_stops_the_run():
    guard = BudgetGuard(Budget(max_steps=2))
    guard.charge(steps=1)
    guard.charge(steps=1)
    with pytest.raises(BudgetExceeded, match="steps"):
        guard.charge(steps=1)


def test_spend_ceiling_stops_the_run():
    guard = BudgetGuard(Budget(max_millicents=100))
    with pytest.raises(BudgetExceeded, match="millicents"):
        guard.charge(millicents=150)


def test_wall_ceiling_uses_injected_clock():
    t = [0.0]
    guard = BudgetGuard(Budget(max_wall_seconds=10), clock=lambda: t[0])
    t[0] = 11.0
    with pytest.raises(BudgetExceeded, match="wall"):
        guard.check_wall()


def test_kill_switch_blocks_after_engage():
    ks = KillSwitch()
    ks.ensure_live()          # fine before
    ks.engage()
    with pytest.raises(KillSwitchEngaged):
        ks.ensure_live()
