from cairn.explain import audit_record, audit_routing, decisive_factors, explain
from cairn.router import RouteRequest, Router, default_policy
from cairn.types import AutonomyTier, CapabilityManifest


def _caps():
    return {
        "principal-architect": CapabilityManifest(
            name="principal-architect", served=["design/adr"], cost_class="frontier",
            autonomy=AutonomyTier.REVIEW, permission_scope=["read"],
        ),
    }


def test_explanation_names_the_decisive_factor():
    r = Router(default_policy(), _caps())
    rec = r.route(RouteRequest(run_id="r", domain="design", action="adr", band="large"))
    text = explain(rec)
    dec = decisive_factors(rec)
    # every factor the ablation calls decisive must appear in the prose
    for d in dec:
        assert d in text


def test_record_is_self_consistent():
    r = Router(default_policy(), _caps())
    rec = r.route(RouteRequest(run_id="r", domain="design", action="adr", band="large"))
    assert audit_record(rec).self_consistent


def test_audit_routing_confirms_dependence_on_inputs():
    r = Router(default_policy(), _caps())
    req = RouteRequest(run_id="r", domain="design", action="adr", band="large",
                       untrusted=True)
    report = audit_routing(r, req)
    assert report.ok, report.findings


def test_disqualified_candidate_does_not_fake_decisive_factors():
    caps = {
        "code-reviewer": CapabilityManifest(
            name="code-reviewer", served=["review/falsify"], cost_class="mid",
            permission_scope=["read"]),
        "adversarial-critic": CapabilityManifest(
            name="adversarial-critic", served=["review/falsify"], cost_class="mid",
            permission_scope=["read", "deep_read"]),
    }
    r = Router(default_policy(), caps)
    rec = r.route(RouteRequest(run_id="r", domain="review", action="falsify",
                               required_verbs=("deep_read",)))
    report = audit_record(rec, explain(rec))
    assert report.ok, report.findings


def test_a_sub_score_every_candidate_shares_is_never_decisive():
    r = Router(default_policy(), {})
    rec = r.route(RouteRequest(run_id="r", domain="security", action="verify", band="trivial"))
    assert decisive_factors(rec) == ["cost_penalty"]


def test_gate_explanation_names_each_checker_and_its_reason():
    from cairn.types import GateOutcome
    from cairn.verify.gate import FunctionVerifier, VerificationGate, VerifierResult
    gate = VerificationGate([
        FunctionVerifier("tests", "ci", lambda _: VerifierResult(GateOutcome.PASS, "exit 0: 12 passed", "ci")),
        FunctionVerifier("review", "model-review",
                         lambda _: VerifierResult(GateOutcome.REJECT, "misses the null case", "model-review")),
    ], min_pass=2)
    text = explain(gate.evaluate({}, run_id="r", subtask_id="s0"))
    assert "tests (ci): pass. exit 0: 12 passed" in text
    assert "review (model-review): reject. misses the null case" in text
