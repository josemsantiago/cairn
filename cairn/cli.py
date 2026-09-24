"""`cairn` command line. Small on purpose — it wires existing pieces, no logic."""

from __future__ import annotations

import argparse
import sys

from .app import default_stack
from .explain import explain
from .ledger import Ledger


def _demo_cve(args: argparse.Namespace) -> int:
    from .integrations import JiraIssue, StubGitHub, StubJira
    from .triggers import CVEAdvisory, CVEHandler

    stack = default_stack(":memory:")
    gh = StubGitHub(security_mode=True)
    jira = StubJira(issues={"SEC-1": JiraIssue(key="SEC-1", summary="cves", status="open")})
    handler = CVEHandler(github=gh, jira=jira, ledger=stack.ledger,
                         provenance=stack.provenance, router=stack.router)
    adv = CVEAdvisory(
        advisory_id="GHSA-demo", repo="acme/api", base_sha="abc123",
        package="leftpad", fixed_version="1.3.1", severity="critical",
        summary="Upgrade leftpad; the vulnerable range is < 1.3.1.",
        tracking_jira="SEC-1")
    result = handler.handle(adv)

    print(f"action: {result.action}")
    print(f"branch: {result.branch}   draft PR: #{result.pr_number}")
    print(f"review required: {result.review_required}")
    print("\n--- explanation ---")
    print(result.explanation)
    print("\n--- ledger ---")
    print(f"decisions recorded: {len(stack.ledger)}")
    print(f"chain verifies: {stack.ledger.verify_chain()}")
    return 0


def _verify_ledger(args: argparse.Namespace) -> int:
    led = Ledger(args.db)
    try:
        led.verify_chain()
    except Exception as e:
        print(f"TAMPER: {e}")
        return 1
    print(f"ok: {len(led)} decisions, chain intact")
    return 0


def _explain(args: argparse.Namespace) -> int:
    led = Ledger(args.db)
    rec = led.get(args.decision_id)
    if rec is None:
        print(f"no such decision: {args.decision_id}")
        return 1
    print(explain(rec))
    return 0


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="cairn", description=__doc__)
    sub = p.add_subparsers(dest="cmd", required=True)

    demo = sub.add_parser("demo", help="run a self-contained flow")
    demo.add_argument("which", choices=["cve"])
    demo.set_defaults(fn=_demo_cve)

    ver = sub.add_parser("verify-ledger", help="verify a ledger's hash chain")
    ver.add_argument("db")
    ver.set_defaults(fn=_verify_ledger)

    ex = sub.add_parser("explain", help="explain one decision")
    ex.add_argument("db")
    ex.add_argument("decision_id")
    ex.set_defaults(fn=_explain)

    args = p.parse_args(argv)
    return args.fn(args)


if __name__ == "__main__":
    sys.exit(main())
