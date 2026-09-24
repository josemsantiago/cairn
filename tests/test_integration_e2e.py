"""The whole system composes: plan -> route -> gate -> ledger -> explain, with the
memory learning loop and observable spans, and the signed chain verifying."""

from cairn.app import default_stack
from cairn.explain import audit_record, explain
from cairn.memory import Episode
from cairn.planner import PlanCache, Planner
from cairn.router import RouteRequest
from cairn.types import GateOutcome
from cairn.verify import FunctionVerifier, VerificationGate, VerifierResult


def _pipeline():
    stack = default_stack(":memory:")
    planner = Planner(ledger=stack.ledger, cache=PlanCache())
    plan = planner.plan("Fix the auth bug and add a regression test", run_id="run1")
    routes = [stack.router.route(RouteRequest(
        run_id="run1", domain=s.domain, action=s.action, subtask_id=s.id,
        trace_id="run1")) for s in plan.subtasks]
    verifiers = [
        FunctionVerifier("reviewer", "anthropic",
                         lambda s: VerifierResult(GateOutcome.PASS, "ok", "anthropic")),
        FunctionVerifier("qa", "ci",
                         lambda s: VerifierResult(GateOutcome.PASS, "green", "ci")),
    ]
    gate = VerificationGate(verifiers, min_pass=2, ledger=stack.ledger)
    verdict = gate.evaluate({"diff": "..."}, run_id="run1", subtask_id="s0")
    return stack, plan, routes, verdict


def test_pipeline_plans_routes_and_gates():
    _stack, plan, routes, verdict = _pipeline()
    assert len(plan.waves) >= 2, "testing should wait for the fix"
    assert all(r.verdict_token.startswith("ROUTE:") for r in routes), "every subtask routed"
    assert verdict.verdict_token == "GATE:pass"


def test_pipeline_is_explainable_verifiable_and_learns():
    stack, _plan, routes, _verdict = _pipeline()
    assert "ROUTE:" in explain(routes[0], stack.provenance)
    assert audit_record(routes[0]).ok, "route record is self-consistent"
    assert stack.tracer.spans, "routing emitted observable spans"
    assert stack.ledger.verify_chain(stack.verify_key) is True
    for i in range(4):
        stack.memory.record(Episode(f"e{i}", "code", "implementer", "GATE:pass", True, i))
    enriched = stack.memory.apply_reliability(stack.capabilities)
    assert enriched["implementer"].reliability == {"runs": 4, "passes": 4}
