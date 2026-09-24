import pytest

from cairn.errors import RoutingError
from cairn.ledger import Ledger
from cairn.router import RouteRequest, Router, default_policy
from cairn.types import AutonomyTier, CapabilityManifest


def _caps():
    return {
        "implementer": CapabilityManifest(
            name="implementer", served=["code/write"], cost_class="mid",
            autonomy=AutonomyTier.REVIEW, permission_scope=["edit", "run_tests"],
        ),
        "security-reviewer": CapabilityManifest(
            name="security-reviewer", served=["security/verify"], cost_class="frontier",
            autonomy=AutonomyTier.READ_ONLY, permission_scope=["read", "scan"],
        ),
    }


def test_same_request_same_policy_routes_the_same_way():
    r = Router(default_policy(), _caps())
    req = RouteRequest(run_id="r", domain="code", action="write", band="small",
                       subtask_id="s1")
    a, b = r.route(req), Router(default_policy(), _caps()).route(req)
    assert a.chosen.option == b.chosen.option == "implementer:claude-sonnet-5"
    assert a.verdict_token == "ROUTE:implementer"


def test_route_is_logged_with_candidates_and_policy_version():
    led = Ledger()
    r = Router(default_policy(), _caps(), ledger=led)
    rec = r.route(RouteRequest(run_id="r", domain="security", action="verify",
                               band="moderate", subtask_id="s1"))
    assert rec.policy.rule_version == default_policy().version
    assert rec.candidates and rec.chosen.decision_margin >= 0
    assert len(led.query(run_id="r")) == 1


def test_untrusted_content_forces_review():
    r = Router(default_policy(), _caps())
    rec = r.route(RouteRequest(run_id="r", domain="security", action="verify",
                               untrusted=True))
    assert rec.outcome.external_ids["review_required"] == "true"


def test_missing_permission_disqualifies_the_only_candidate():
    caps = _caps()
    caps["implementer"] = CapabilityManifest(
        name="implementer", served=["code/write"], permission_scope=["read"],
    )
    r = Router(default_policy(), caps)
    with pytest.raises(RoutingError, match="disqualified"):
        r.route(RouteRequest(run_id="r", domain="code", action="write",
                             required_verbs=("edit",)))


def test_autonomous_winner_on_trusted_input_is_flagged_for_review():
    from cairn.types import RetentionTier
    caps = {"implementer": CapabilityManifest(
        name="implementer", served=["code/write"], cost_class="mid",
        autonomy=AutonomyTier.AUTONOMOUS, permission_scope=["edit"])}
    r = Router(default_policy(), caps)
    rec = r.route(RouteRequest(run_id="r", domain="code", action="write"))
    assert rec.outcome.external_ids["review_required"] == "true"
    assert rec.tier is RetentionTier.T2
