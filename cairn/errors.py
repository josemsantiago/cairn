"""Cairn's exception hierarchy. One base so callers can catch the whole family."""

from __future__ import annotations


class CairnError(Exception):
    """Base for every error Cairn raises deliberately."""


class GraphError(CairnError):
    """Malformed graph: dangling edge, bad node type, unreachable node."""


class CycleError(GraphError):
    """The dependency graph has a cycle and cannot be scheduled."""

    def __init__(self, cycle: list[str]):
        self.cycle = cycle
        super().__init__("dependency cycle: " + " -> ".join(cycle + cycle[:1]))


class LedgerError(CairnError):
    """Ledger integrity or usage error."""


class TamperError(LedgerError):
    """The hash chain does not verify — a record was altered or removed."""


class RoutingError(CairnError):
    """No policy rule matched and no fallback was configured."""


class PolicyDenied(CairnError):
    """An action was blocked by the autonomy or capability policy."""


class GateRejected(CairnError):
    """The verification gate rejected an output."""
