"""Run the CVE-to-draft-branch flow against in-memory stubs.

    python examples/cve_demo.py

Shows the whole path: an untrusted advisory is quarantined, routed to a
read-only security specialist, the patch is admitted by a multi-family gate, a
DRAFT PR is opened (never merged), and every decision is explained from the
ledger — whose hash chain then verifies.
"""

from __future__ import annotations

from cairn.app import default_stack
from cairn.explain import explain
from cairn.integrations import JiraIssue, StubGitHub, StubJira
from cairn.triggers import CVEAdvisory, CVEHandler


def main() -> None:
    stack = default_stack(":memory:")
    gh = StubGitHub(security_mode=True)
    jira = StubJira(issues={"SEC-42": JiraIssue(key="SEC-42", summary="CVE tracking",
                                                status="open")})
    handler = CVEHandler(github=gh, jira=jira, ledger=stack.ledger,
                         provenance=stack.provenance, router=stack.router)

    advisory = CVEAdvisory(
        advisory_id="GHSA-2026-0001", repo="acme/payments", base_sha="9f1c2a",
        package="urllib3", fixed_version="2.5.1", severity="high",
        summary="SSRF in urllib3 in versions before 2.5.1; upgrade to the patched release.",
        tracking_jira="SEC-42")
    # A summary carrying an injection payload would be flagged and escalated
    # instead of opening a PR — see tests/test_cve_flow.py.

    result = handler.handle(advisory)

    print("=" * 68)
    print(f"CVE flow result: {result.action}")
    print("=" * 68)
    print(result.explanation)
    print()
    print(f"Decisions recorded : {len(stack.ledger)}")
    print(f"Ledger chain intact: {stack.ledger.verify_chain()}")
    print()
    print("Per-decision trail for this run:")
    for rec in stack.ledger.query(run_id=f"cve:{advisory.advisory_id}:{advisory.repo}"):
        print(f"  [{rec.decision_type.value:9}] {rec.verdict_token}")


if __name__ == "__main__":
    main()
