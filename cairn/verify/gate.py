"""Admission control: the last check before a subject's output is trusted.

A hostile-review finding drives the design: verifiers drawn from the same
model family fail the same way on the same input, so a quorum of correlated
judges is not a quorum at all. Two rules follow.

1. Dense evaluation. Every verifier runs, always. Short-circuiting on the
   first pass or fail throws away the independence a panel is for.
2. Fail-closed combination. One REJECT sinks the gate regardless of how many
   verifiers passed. Reaching `min_pass` PASS verdicts is necessary but not
   sufficient — when the panel spans two or more families, at least two of
   those families must be among the passers, so a single compromised or
   miscalibrated family cannot carry the vote alone.

The gate never reads verifier prose. It reads `VerifierResult.verdict`, a
GateOutcome, and combines those tokens. `reason` is carried for the audit
trail only.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable, Optional, Protocol, Sequence

from ..ledger.store import Ledger
from ..types import Candidate, DecisionRecord, DecisionType, GateOutcome, RetentionTier

Verdict = GateOutcome  # PASS | ESCALATE | REJECT, read as a token, never parsed from prose

_VERDICT_SCORE = {GateOutcome.PASS: 1000, GateOutcome.ESCALATE: 500, GateOutcome.REJECT: 0}


@dataclass(frozen=True)
class VerifierResult:
    verdict: GateOutcome
    reason: str
    family: str  # model family or verifier class; the gate groups on this


class Verifier(Protocol):
    name: str
    family: str

    def verify(self, subject: Any) -> VerifierResult: ...


@dataclass(frozen=True)
class FunctionVerifier:
    """Wrap a plain function as a Verifier. For tests and simple checks."""
    name: str
    family: str
    fn: Callable[[Any], VerifierResult]

    def verify(self, subject: Any) -> VerifierResult:
        return self.fn(subject)


class VerificationGate:
    """Runs a panel of verifiers and combines their verdicts, fail-closed.

    `min_pass` is the floor on PASS verdicts. When the panel spans two or
    more distinct families, that floor is not enough by itself: passes must
    come from at least two of those families, or the gate escalates instead
    of passing. A single family can never satisfy the gate on its own once a
    second family is present in the panel.
    """

    def __init__(
        self,
        verifiers: Sequence[Verifier],
        *,
        min_pass: int,
        ledger: Optional[Ledger] = None,
    ) -> None:
        if min_pass < 1:
            raise ValueError("min_pass must be at least 1")
        self.verifiers = list(verifiers)
        self.min_pass = min_pass
        self.ledger = ledger
        self._seq = 0

    def evaluate(
        self,
        subject: Any,
        *,
        run_id: str,
        subtask_id: Optional[str] = None,
        node_id: Optional[str] = None,
        trace_id: Optional[str] = None,
    ) -> DecisionRecord:
        results = [(v, v.verify(subject)) for v in self.verifiers]
        outcome = self._combine(results)

        candidates = []
        for v, result in results:
            passed = result.verdict is GateOutcome.PASS
            candidates.append(Candidate(
                option=v.name,
                score=_VERDICT_SCORE[result.verdict],
                sub_scores={"verdict": _VERDICT_SCORE[result.verdict]},
                rejected_reason=None if passed
                else f"{result.verdict.value} ({v.family}): {result.reason}",
            ))

        self._seq += 1
        did = f"{run_id}:gate:{subtask_id or 'root'}:{self._seq}"
        rec = DecisionRecord(
            decision_id=did,
            run_id=run_id,
            subtask_id=subtask_id,
            node_id=node_id,
            trace_id=trace_id,
            ts_monotonic=self._seq,
            decision_type=DecisionType.GATE,
            candidates=candidates,
            verdict_token=f"GATE:{outcome.value}",
            rationale_ref=did,
            tier=RetentionTier.T2 if outcome is not GateOutcome.PASS else RetentionTier.T1,
        )
        for v, result in results:
            rec.outcome.external_ids[f"family:{v.name}"] = v.family
            rec.outcome.external_ids[f"reason:{v.name}"] = result.reason[:300]
        rec.outcome.status = outcome.value

        if self.ledger is not None:
            self.ledger.append(rec)
        return rec

    def _combine(self, results: list[tuple[Verifier, VerifierResult]]) -> GateOutcome:
        if any(r.verdict is GateOutcome.REJECT for _, r in results):
            return GateOutcome.REJECT

        passing = [(v, r) for v, r in results if r.verdict is GateOutcome.PASS]
        if len(passing) < self.min_pass:
            return GateOutcome.ESCALATE

        all_families = {v.family for v, _ in results}
        passing_families = {v.family for v, _ in passing}
        if len(all_families) >= 2 and len(passing_families) < 2:
            return GateOutcome.ESCALATE

        return GateOutcome.PASS


def cohen_kappa(a: Sequence[GateOutcome], b: Sequence[GateOutcome]) -> int:
    """Cohen's kappa between two verdict sequences, scaled to -1000..1000.

    Compares a verifier's verdicts against a gold sequence (or another
    verifier's, for cross-family correlation checks) for calibration
    reporting. It never feeds back into `VerificationGate.evaluate`.
    """
    if len(a) != len(b):
        raise ValueError("sequences must be the same length")
    n = len(a)
    if n == 0:
        return 1000  # vacuously perfect agreement on nothing

    agree = sum(1 for x, y in zip(a, b) if x == y)
    po = agree / n

    categories = set(a) | set(b)
    pe = sum((a.count(c) / n) * (b.count(c) / n) for c in categories)

    if pe >= 1.0:
        kappa = 1.0 if po >= 1.0 else 0.0
    else:
        kappa = (po - pe) / (1 - pe)

    return max(-1000, min(1000, round(kappa * 1000)))
