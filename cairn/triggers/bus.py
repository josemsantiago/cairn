"""The trigger bus: cron and event sources fire complete workflows, once each.

Delivery is at-least-once (a webhook retries, a scheduler double-fires across a
restart), so every dispatch runs under the durable runner keyed by the event's
idempotency id — a redelivered event replays to its recorded result and repeats no
side effect. Each dispatch also passes the kill switch and charges the budget, and
lands a TRIGGER decision in the ledger, so an unattended run is bounded and
auditable.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Callable, Optional, Protocol

from ..durable import DurableRunner, idempotency_key
from ..retry import retry_call
from ..govern import BudgetGuard, KillSwitch
from ..ledger import Ledger
from ..types import DecisionRecord, DecisionType, RetentionTier


@dataclass(frozen=True)
class Event:
    kind: str                 # "cron" | "webhook" | "advisory" | ...
    source: str               # where it came from
    id: str                   # idempotency seed: unique per logical occurrence
    payload: dict = field(default_factory=dict)


class Trigger(Protocol):
    name: str

    def matches(self, event: Event) -> bool: ...

    def handle(self, event: Event) -> Any: ...


@dataclass
class FunctionTrigger:
    """Wrap a predicate + handler as a Trigger."""
    name: str
    predicate: Callable[[Event], bool]
    handler: Callable[[Event], Any]

    def matches(self, event: Event) -> bool:
        return self.predicate(event)

    def handle(self, event: Event) -> Any:
        return self.handler(event)


# minute, hour, day-of-month, month, day-of-week — inclusive bounds per field.
_CRON_BOUNDS = ((0, 59), (0, 23), (1, 31), (1, 12), (0, 7))


def _cron_field(spec: str, value: int, lo_bound: int, hi_bound: int) -> bool:
    """Match one cron field, range-aware so `*/N` steps from the field's own low
    bound (day-of-month `*/2` is odd days, not even) and `X-Y/S` doesn't crash."""
    for part in spec.split(","):
        step = 1
        if "/" in part:
            part, step_s = part.split("/", 1)
            step = int(step_s)
        if part == "*":
            lo, hi = lo_bound, hi_bound
        elif "-" in part:
            lo, hi = (int(x) for x in part.split("-"))
        elif step == 1:
            if int(part) == value:
                return True
            continue
        else:
            lo, hi = int(part), hi_bound
        if lo <= value <= hi and (value - lo) % step == 0:
            return True
    return False


class CronSchedule:
    """A five-field cron expression: minute hour day-of-month month day-of-week.

    `due(dt)` is a pure function of the given time, so scheduling is testable
    without a wall clock. Day-of-week follows standard cron: 0 or 7 is Sunday,
    1 is Monday.
    """

    def __init__(self, expr: str) -> None:
        parts = expr.split()
        if len(parts) != 5:
            raise ValueError(f"cron needs 5 fields, got {len(parts)}: {expr!r}")
        self.minute, self.hour, self.dom, self.month, self.dow = parts

    def due(self, dt: datetime) -> bool:
        fields = ((self.minute, dt.minute), (self.hour, dt.hour),
                  (self.dom, dt.day), (self.month, dt.month))
        for (spec, value), (lo, hi) in zip(fields, _CRON_BOUNDS[:4]):
            if not _cron_field(spec, value, lo, hi):
                return False
        cron_dow = (dt.weekday() + 1) % 7  # Python Mon=0 -> cron Sun=0
        return _cron_field(self.dow, cron_dow, 0, 7) or (
            cron_dow == 0 and _cron_field(self.dow, 7, 0, 7))


class TriggerBus:
    def __init__(
        self,
        runner: DurableRunner,
        ledger: Ledger,
        *,
        budget: Optional[BudgetGuard] = None,
        kill_switch: Optional[KillSwitch] = None,
    ) -> None:
        self.runner = runner
        self.ledger = ledger
        self.budget = budget
        self.kill_switch = kill_switch
        self._triggers: list[Trigger] = []
        self._seq = 0

    def register(self, trigger: Trigger) -> None:
        self._triggers.append(trigger)

    def dispatch(self, event: Event) -> list[Any]:
        """Run every matching trigger once for this event. Returns their results."""
        results: list[Any] = []
        for trigger in self._triggers:
            if not trigger.matches(event):
                continue
            # Kill switch is checked on every delivery, including a replay — an
            # engaged switch stops all activity. Budget and the audit record run
            # INSIDE the durable step, so a benign redelivery neither re-charges
            # nor writes a duplicate TRIGGER row.
            if self.kill_switch is not None:
                self.kill_switch.ensure_live()
            key = idempotency_key("trigger", trigger.name, event.id)

            def _do(t=trigger):
                if self.budget is not None:
                    self.budget.charge(steps=1)
                self._record(event, t.name)
                # Every decision and write inside a handler is journaled, so a retry
                # replays what already happened and only repeats the step that failed.
                # Only a TransientError retries: the HTTP layer raises it for a rate
                # limit, or for a read that failed; never for a write that may have landed.
                return retry_call(lambda: t.handle(event))

            results.append(self.runner.step(key, _do))
        return results

    def _record(self, event: Event, trigger_name: str) -> None:
        self._seq += 1
        did = f"trigger:{event.id}:{trigger_name}:{self._seq}"
        rec = DecisionRecord(
            decision_id=did, run_id=f"trigger:{event.id}",
            ts_monotonic=self._seq, decision_type=DecisionType.TRIGGER,
            trigger_context=f"{event.kind}:{event.source}",
            verdict_token=f"TRIGGER:{trigger_name}", rationale_ref=did,
            tier=RetentionTier.T1)
        rec.outcome.external_ids["event_id"] = event.id
        self.ledger.append(rec)
