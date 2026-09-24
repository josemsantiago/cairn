"""The whole system composes: plan -> route -> gate -> ledger -> explain, with the
memory learning loop and observable spans, and the chain verifying at the end."""

from cairn.app import default_stack
from cairn.explain import audit_record, explain
from cairn.memory import Episode
from cairn.planner import PlanCache, Planner
from cairn.router import RouteRequest
from cairn.types import GateOutcome
from cairn.verify import FunctionVerifier, VerificationGate, VerifierResult


def test_full_pipeline_plan_route_gate_explain_learn():
    stack = default_stack(":memory:")

    # Plan a multi-domain task; the planner logs to the same ledger.
    planner = Planner(ledger=stack.ledger, cache=PlanCache())
    plan = planner.plan("Fix the auth bug and add a regression test", run_id="run1")
    assert len(plan.waves) >= 2  # testing waits for the fix

    # Route each subtask through the real router (logged + traced).
    routes = [stack.router.route(RouteRequest(
        run_id="run1", domain=s.domain, action=s.action, subtask_id=s.id,
        trace_id="run1")) for s in plan.subtasks]
    assert all(r.verdict_token.startswith("ROUTE:") for r in routes)

    # Admit an output through a dense, multi-family gate.
    verifiers = [
        FunctionVerifier("reviewer", "anthropic",
                         lambda s: VerifierResult(GateOutcome.PASS, "ok", "anthropic")),
        FunctionVerifier("qa", "ci",
                         lambda s: VerifierResult(GateOutcome.PASS, "green", "ci")),
    ]
    gate = VerificationGate(verifiers, min_pass=2, ledger=stack.ledger)
    verdict = gate.evaluate({"diff": "..."}, run_id="run1", subtask_id="s0")
    assert verdict.verdict_token == "GATE:pass"

    # Every decision is explainable and the record is self-consistent.
    text = explain(routes[0], stack.provenance)
    assert "ROUTE:" in text
    assert audit_record(routes[0]).ok

    # Routing emitted observable spans, and the ledger chain verifies (signed).
    assert stack.tracer.spans
    assert stack.ledger.verify_chain(stack.verify_key) is True

    # The learning loop: record outcomes, re-enrich the bench, reliability shows up.
    for i in range(4):
        stack.memory.record(Episode(f"e{i}", "code", "implementer", "GATE:pass", True, i))
    enriched = stack.memory.apply_reliability(stack.capabilities)
    assert enriched["implementer"].reliability == {"runs": 4, "passes": 4}
