"""The router: a pure function from request to a scored, logged routing decision.

No model runs here. The policy table and the capability manifests fully
determine the route, so the same request under the same policy version always
routes the same way — and the whole calculation lands in the ledger as
candidates + integer sub-scores + margin, which is what makes the route
explainable and auditable rather than a black box.

Security note (the lethal-trifecta guard): when the request carries untrusted
external content, any autonomous candidate is penalized hard so a review-gated
specialist wins, and the decision is stamped review_required. The autonomy layer
enforces this again at action time; here we just refuse to *route* external
content straight to an unattended actor.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

from ..errors import RoutingError
from ..ledger.provenance import ProvenanceGraph
from ..ledger.store import Ledger
from ..types import (
    AutonomyTier, Candidate, CapabilityManifest, Chosen, DecisionRecord,
    DecisionType, ModelRef, PolicyCheck, PolicyRef, ProvEdgeKind, ProvNodeKind,
    RetentionTier,
)
from .policy import Policy

LOW_MARGIN = 150  # below this, the route is flagged for a human look

_COST_PENALTY = {
    "trivial":  {"cheap": 0,   "mid": 120, "frontier": 320},
    "small":    {"cheap": 0,   "mid": 60,  "frontier": 220},
    "moderate": {"cheap": 80,  "mid": 0,   "frontier": 80},
    "large":    {"cheap": 200, "mid": 40,  "frontier": 0},
}
_UNTRUSTED_AUTONOMY_PENALTY = 500


@dataclass(frozen=True)
class RouteRequest:
    run_id: str
    domain: str
    action: str
    band: str = "small"
    subtask_id: Optional[str] = None
    required_verbs: tuple[str, ...] = ()
    untrusted: bool = False
    billing_mode: str = "api"
    trace_id: Optional[str] = None
    evidence_nodes: tuple[str, ...] = ()


class Router:
    def __init__(
        self,
        policy: Policy,
        capabilities: dict[str, CapabilityManifest] | None = None,
        ledger: Ledger | None = None,
        provenance: ProvenanceGraph | None = None,
        tracer=None,
    ) -> None:
        self.policy = policy
        self.capabilities = capabilities or {}
        self.ledger = ledger
        self.provenance = provenance
        self.tracer = tracer
        self._seq = 0

    def route(self, req: RouteRequest) -> DecisionRecord:
        rule = self.policy.select(req.domain, req.action, req.band)
        if rule is None:
            raise RoutingError(f"no rule for {req.domain}/{req.action}@{req.band}")

        scored: list[Candidate] = []
        for spec in rule.candidates:
            cap = self.capabilities.get(spec.agent)
            sub, reason = self._score(spec, req, cap)
            net = max(0, min(1000, sub["net"]))
            scored.append(Candidate(
                option=f"{spec.agent}:{spec.model}",
                score=net,
                sub_scores={k: v for k, v in sub.items() if k != "net"},
                rejected_reason=reason,
            ))

        # deterministic ranking: score desc, then option name
        order = sorted(range(len(scored)), key=lambda i: (-scored[i].score, scored[i].option))
        ranked = [scored[i] for i in order]
        winner = ranked[0]
        if winner.score == 0:
            raise RoutingError(
                f"every candidate disqualified for {req.domain}/{req.action}: "
                + "; ".join(f"{c.option}: {c.rejected_reason}" for c in ranked)
            )
        runner_up = ranked[1].score if len(ranked) > 1 else 0
        margin = winner.score - runner_up
        for c in ranked[1:]:
            if c.rejected_reason is None:
                c.rejected_reason = f"lower score ({c.score} < {winner.score})"

        winning_spec = next(s for s in rule.candidates
                            if f"{s.agent}:{s.model}" == winner.option)
        winning_cap = self.capabilities.get(winning_spec.agent)
        review_required = req.untrusted or self._is_autonomous(winning_spec, winning_cap)

        checks = [
            PolicyCheck(name="permission",
                        outcome="pass" if winner.rejected_reason is None else "fail"),
            PolicyCheck(name="margin",
                        outcome="flag" if margin < LOW_MARGIN else "pass",
                        detail=f"margin={margin}"),
            PolicyCheck(name="untrusted_content",
                        outcome="review_required" if req.untrusted else "n/a"),
        ]
        self._seq += 1
        did = f"{req.run_id}:route:{req.subtask_id or 'root'}:{self._seq}"
        rec = DecisionRecord(
            decision_id=did,
            run_id=req.run_id,
            subtask_id=req.subtask_id,
            trace_id=req.trace_id,
            node_id=req.subtask_id,
            ts_monotonic=self._seq,
            decision_type=DecisionType.ROUTE,
            candidates=ranked,
            chosen=Chosen(option=winner.option, decision_margin=margin),
            policy=PolicyRef(rule_id=rule.rule_id, rule_version=self.policy.version,
                             checks=checks),
            verdict_token=f"ROUTE:{winning_spec.agent}",
            model=ModelRef(id=winning_spec.model, effort=winning_spec.effort,
                           billing_mode=req.billing_mode),
            rationale_ref=did,
            tier=RetentionTier.T2 if review_required else RetentionTier.T1,
        )
        rec.outcome.external_ids["review_required"] = "true" if review_required else "false"
        rec.outcome.external_ids["token_budget"] = str(winning_spec.token_budget)

        if self.provenance is not None:
            self.provenance.add_node(did, ProvNodeKind.DECISION, run_id=req.run_id,
                                     label=rec.verdict_token)
            for ev in req.evidence_nodes:
                self.provenance.add_edge(ev, did, ProvEdgeKind.SUPPORTS)
        if self.ledger is not None:
            self.ledger.append(rec)
        if self.tracer is not None:
            self.tracer.decision_span(rec)
        return rec

    # --- scoring -----------------------------------------------------------

    def _score(self, spec, req: RouteRequest, cap: CapabilityManifest | None):
        skill = self._skill(cap, req)
        cost = _COST_PENALTY.get(req.band, _COST_PENALTY["small"]).get(spec.cost_class, 0)
        autonomy_pen = 0
        if req.untrusted and self._is_autonomous(spec, cap):
            autonomy_pen = _UNTRUSTED_AUTONOMY_PENALTY
        reliability = 0
        reason = None
        if cap is not None:
            runs = cap.reliability.get("runs", 0)
            passes = cap.reliability.get("passes", 0)
            reliability = int(100 * passes / runs) if runs else 0
            if req.required_verbs and cap.permission_scope:
                missing = [v for v in req.required_verbs if v not in cap.permission_scope]
                if missing:
                    reason = f"missing permission: {','.join(missing)}"
        net = skill - cost - autonomy_pen + reliability
        if reason is not None:
            net = 0
        return (
            {"skill_match": skill, "cost_penalty": cost, "autonomy_fit": -autonomy_pen,
             "reliability": reliability, "net": net},
            reason,
        )

    def _skill(self, cap: CapabilityManifest | None, req: RouteRequest) -> int:
        if cap is None:
            return 500  # no manifest yet; policy still chose it, so mid-trust
        want = f"{req.domain}/{req.action}"
        if want in cap.served:
            return 1000
        if any(s.split("/", 1)[0] == req.domain for s in cap.served):
            return 600
        return 250

    def _is_autonomous(self, spec, cap: CapabilityManifest | None = None) -> bool:
        if cap is not None:
            return cap.autonomy is AutonomyTier.AUTONOMOUS
        return False
