"""Autonomy guardrails: budget ceilings and a kill switch.

Unsupervised runs need hard limits that the control plane enforces, not the
model. A BudgetGuard caps spend, steps, and wall-clock for one run; a KillSwitch
stops everything at once. Both raise rather than warn — a breached limit ends the
run, it does not degrade quietly.

The kill switch here is the in-process half. The durable half, in production, is
revoking the run's scoped credential so a distributed worker cannot act after the
switch is thrown; that lives in the secrets broker (roadmap).
"""

from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Callable, Optional

from ..errors import CairnError


class BudgetExceeded(CairnError):
    """A run hit its dollar, step, or wall-clock ceiling."""


class KillSwitchEngaged(CairnError):
    """The kill switch was thrown; no further action is permitted."""


@dataclass(frozen=True)
class Budget:
    max_millicents: Optional[int] = None
    max_steps: Optional[int] = None
    max_wall_seconds: Optional[int] = None


class BudgetGuard:
    def __init__(self, budget: Budget, clock: Callable[[], float] = time.monotonic) -> None:
        self.budget = budget
        self._clock = clock
        self._start = clock()
        self._millicents = 0
        self._steps = 0

    def charge(self, millicents: int = 0, steps: int = 1) -> None:
        """Record spend and step use, then enforce every ceiling. Raises on breach."""
        self._millicents += millicents
        self._steps += steps
        b = self.budget
        if b.max_millicents is not None and self._millicents > b.max_millicents:
            raise BudgetExceeded(f"spend {self._millicents} > {b.max_millicents} millicents")
        if b.max_steps is not None and self._steps > b.max_steps:
            raise BudgetExceeded(f"steps {self._steps} > {b.max_steps}")
        self.check_wall()

    def check_wall(self) -> None:
        b = self.budget
        if b.max_wall_seconds is not None:
            elapsed = self._clock() - self._start
            if elapsed > b.max_wall_seconds:
                raise BudgetExceeded(f"wall {elapsed:.0f}s > {b.max_wall_seconds}s")

    def spent(self) -> dict:
        return {"millicents": self._millicents, "steps": self._steps,
                "wall_seconds": int(self._clock() - self._start)}


class KillSwitch:
    def __init__(self) -> None:
        self._engaged = False

    def engage(self) -> None:
        self._engaged = True

    @property
    def engaged(self) -> bool:
        return self._engaged

    def ensure_live(self) -> None:
        if self._engaged:
            raise KillSwitchEngaged("kill switch is engaged")
