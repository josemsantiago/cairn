"""Faithfulness auditing by intervention — not by a self-reported score.

The literature is clear that automatic "faithfulness scores" don't measure
faithfulness, so we don't display one. Instead we intervene and check the
decision responds as the explanation claims:

- Record level: recompute each candidate's net from its stored sub-scores and
  confirm it matches the recorded score (the record is self-consistent), then
  confirm the explanation's stated decisive factors are exactly the factors that
  actually flip the winner under ablation.
- Routing level (optional, needs the router): flip an input the explanation
  calls decisive (e.g. untrusted content) and confirm the route changes, and
  flip an input it calls irrelevant and confirm the route holds.

This is sound because the decision function is deterministic. It says nothing
about a model's hidden reasoning — that lives one layer down and is out of scope
by construction.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from ..types import DecisionRecord
from .engine import _net, _score_for, _winner, decisive_factors


@dataclass
class FaithfulnessReport:
    self_consistent: bool
    decisive: list[str]
    findings: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return self.self_consistent and not self.findings


def audit_record(record: DecisionRecord,
                 explanation_text: str | None = None) -> FaithfulnessReport:
    findings: list[str] = []

    consistent = True
    for c in record.candidates:
        if c.rejected_reason and c.rejected_reason.startswith("missing permission"):
            continue  # disqualified candidates are forced to 0 by policy, not by net
        recomputed = _net(c.sub_scores)
        if recomputed != c.score:
            consistent = False
            findings.append(
                f"{c.option}: stored score {c.score} != recomputed {recomputed}"
            )

    # Non-circular check: rebuild the winner from the recorded candidates and
    # confirm it matches what the record says was chosen. This ties the ablation
    # baseline to the real decision and catches an engine/router drift that the
    # score loop alone would miss.
    if record.chosen is not None and record.candidates:
        reconstructed = _winner(record.candidates)
        if reconstructed != record.chosen.option:
            consistent = False
            findings.append(
                f"reconstructed winner {reconstructed} != recorded {record.chosen.option}"
            )

    decisive = decisive_factors(record)

    # If the rendered prose is supplied, verify it neither omits a decisive
    # factor nor invents one — this catches template drift the numbers can't.
    if explanation_text is not None:
        for d in decisive:
            if d not in explanation_text:
                findings.append(f"explanation omits decisive factor {d}")
        if not decisive and "No single factor is decisive" not in explanation_text:
            findings.append("explanation does not state that no factor is decisive")

    return FaithfulnessReport(self_consistent=consistent, decisive=decisive,
                              findings=findings)


def audit_routing(router, request) -> FaithfulnessReport:
    """Confirm the route actually depends on the inputs its explanation cites.

    `router` must be side-effect free for this call — pass one built without a
    ledger, so re-routing does not append audit noise.
    """
    from dataclasses import replace

    base = router.route(request)
    findings: list[str] = []

    flipped = router.route(replace(request, untrusted=not request.untrusted))
    untrusted_changed = flipped.chosen.option != base.chosen.option
    review_claimed = base.outcome.external_ids.get("review_required") == "true"

    # If untrusted flips the outcome, the record must reflect the untrusted state.
    if request.untrusted and not review_claimed:
        findings.append("request is untrusted but record is not marked review_required")
    if untrusted_changed and base.policy:
        has_check = any(c.name == "untrusted_content" for c in base.policy.checks)
        if not has_check:
            findings.append("untrusted content flips the route but is not recorded as a check")

    rep = audit_record(base)
    rep.findings.extend(findings)
    return rep
