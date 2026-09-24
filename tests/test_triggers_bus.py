from datetime import datetime

import pytest

from cairn.durable import DurableRunner
from cairn.govern import Budget, BudgetExceeded, BudgetGuard, KillSwitch, KillSwitchEngaged
from cairn.ledger import Ledger
from cairn.triggers import CronSchedule, Event, FunctionTrigger, TriggerBus


def test_cron_matches_specific_time():
    # 30 9 * * 1  -> 09:30 on Mondays
    sched = CronSchedule("30 9 * * 1")
    assert sched.due(datetime(2026, 9, 21, 9, 30))       # a Monday
    assert not sched.due(datetime(2026, 9, 21, 9, 31))
    assert not sched.due(datetime(2026, 9, 22, 9, 30))   # Tuesday


def test_cron_step_and_range_fields():
    assert CronSchedule("*/15 * * * *").due(datetime(2026, 1, 1, 0, 45))
    assert CronSchedule("0 9-17 * * *").due(datetime(2026, 1, 1, 13, 0))
    assert not CronSchedule("0 9-17 * * *").due(datetime(2026, 1, 1, 18, 0))


def _bus(**kw):
    led = Ledger()
    return TriggerBus(DurableRunner(), led, **kw), led


def test_dispatch_runs_matching_trigger_once_and_logs_it():
    calls = []
    bus, led = _bus()
    bus.register(FunctionTrigger("count", lambda e: e.kind == "cron",
                                 lambda e: calls.append(e.id) or {"ran": e.id}))
    ev = Event(kind="cron", source="sched", id="check-1@2026-09-24")
    bus.dispatch(ev)
    bus.dispatch(ev)                       # redelivery
    assert calls == ["check-1@2026-09-24"]  # handler ran once
    assert led.query(run_id="trigger:check-1@2026-09-24")


def test_kill_switch_blocks_dispatch():
    ks = KillSwitch()
    ks.engage()
    bus, _ = _bus(kill_switch=ks)
    bus.register(FunctionTrigger("t", lambda e: True, lambda e: {}))
    with pytest.raises(KillSwitchEngaged):
        bus.dispatch(Event("cron", "s", "e1"))


def test_budget_ceiling_stops_dispatch():
    bus, _ = _bus(budget=BudgetGuard(Budget(max_steps=1)))
    bus.register(FunctionTrigger("t", lambda e: True, lambda e: {}))
    bus.dispatch(Event("cron", "s", "e1"))
    with pytest.raises(BudgetExceeded):
        bus.dispatch(Event("cron", "s", "e2"))
