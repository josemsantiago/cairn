"""CVE trigger: an advisory comes in, a draft remediation branch goes out — safely.

This is the flow the blueprint promised and the hostile review stress-tested. It
is deliberately built around the fact that a CVE advisory is *untrusted* text and
the agent can *write*. So:

- The advisory body is quarantined; decisions read structured fields (package,
  fixed version, severity), never the free-text summary. The summary reaches a
  human fenced and inert.
- Every step that changes the world is authorized against the autonomy policy.
  Creating a branch and opening a DRAFT PR are reversible and allowed to an
  autonomous tier; merging never is. This code never merges.
- Each external write goes through the durable runner under an idempotency key,
  so a retry or crash re-opens nothing.
- The patch is admitted only by a dense, multi-family verification gate.
- Every decision lands in the ledger with an explanation rendered from it.

The `assess` and `make_patch` steps are pluggable. The defaults are deterministic
so the flow runs offline and under test; production injects specialist-agent-backed
callables (routed to `security-reviewer` and `implementer`).
"""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field
from typing import Callable, Optional

# Advisory fields flow into branch names, git refs, PR titles, and API paths.
# Constrain them to a safe charset before use rather than trusting downstream
# encoding, and forbid ".." in every field so no traversal survives.
_SAFE_FIELD = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")
_SAFE_REPO = re.compile(r"^[A-Za-z0-9._-]+/[A-Za-z0-9._-]+$")  # exactly owner/repo


def _safe_field(value: str) -> bool:
    return bool(value) and ".." not in value and bool(_SAFE_FIELD.match(value))


def _safe_repo(value: str) -> bool:
    return bool(value) and ".." not in value and bool(_SAFE_REPO.match(value))

from ..durable import DurableRunner, idempotency_key
from ..explain import explain
from ..ledger import Ledger, ProvenanceGraph
from ..router import RouteRequest, Router
from ..security import AuthzOutcome, AutonomyPolicy, quarantine, safe_prompt_block
from ..verify import FunctionVerifier, VerificationGate, VerifierResult
from ..types import (
    AutonomyTier, DecisionRecord, DecisionType, GateOutcome, InputRef, PolicyCheck,
    PolicyRef, ProvEdgeKind, ProvNodeKind, RetentionTier, TrustLevel,
)


@dataclass(frozen=True)
class CVEAdvisory:
    advisory_id: str
    repo: str
    base_sha: str
    package: str
    fixed_version: str
    summary: str                       # untrusted free text
    severity: str = "unknown"
    reachable_hint: Optional[bool] = None
    tracking_jira: Optional[str] = None


@dataclass
class CVEResult:
    advisory_id: str
    action: str                        # no_action | draft_pr_opened | escalated
    reachable: bool
    review_required: bool
    branch: Optional[str] = None
    pr_number: Optional[int] = None
    decision_ids: list[str] = field(default_factory=list)
    explanation: str = ""


# --- default, deterministic model-backed steps ------------------------------

def _default_assess(adv: CVEAdvisory) -> dict:
    """Reachability from structured fields only — never the untrusted summary."""
    if adv.reachable_hint is not None:
        reachable = adv.reachable_hint
    else:
        reachable = adv.severity in ("high", "critical")
    return {"reachable": reachable, "severity": adv.severity,
            "rationale": f"severity={adv.severity}, package={adv.package}"}


def _default_patch(adv: CVEAdvisory) -> dict:
    return {"package": adv.package, "new_version": adv.fixed_version,
            "fixed_version": adv.fixed_version,
            "diff_summary": f"bump {adv.package} to {adv.fixed_version}",
            "tests_pass": True, "scan_clean": True}


def _default_verifiers() -> list[FunctionVerifier]:
    def sec(subj):
        ok = subj["new_version"] == subj["fixed_version"]
        return VerifierResult(GateOutcome.PASS if ok else GateOutcome.REJECT,
                              "patch reaches fixed version" if ok else "wrong version",
                              family="anthropic")

    def tests(subj):
        ok = subj.get("tests_pass", False)
        return VerifierResult(GateOutcome.PASS if ok else GateOutcome.REJECT,
                              "suite green" if ok else "suite failed", family="ci")

    def scan(subj):
        ok = subj.get("scan_clean", False)
        return VerifierResult(GateOutcome.PASS if ok else GateOutcome.REJECT,
                              "advisory closed" if ok else "still flagged", family="osv")

    return [
        FunctionVerifier("security-reviewer", "anthropic", sec),
        FunctionVerifier("test-suite", "ci", tests),
        FunctionVerifier("osv-scanner", "osv", scan),
    ]


class CVEHandler:
    def __init__(
        self,
        *,
        github,
        jira,
        ledger: Ledger,
        provenance: ProvenanceGraph,
        router: Router,
        runner: Optional[DurableRunner] = None,
        autonomy: Optional[AutonomyPolicy] = None,
        gate: Optional[VerificationGate] = None,
        tier: AutonomyTier = AutonomyTier.AUTONOMOUS,
        assess: Callable[[CVEAdvisory], dict] = _default_assess,
        make_patch: Callable[[CVEAdvisory], dict] = _default_patch,
    ) -> None:
        self.gh = github
        self.jira = jira
        self.ledger = ledger
        self.prov = provenance
        self.router = router
        self.runner = runner or DurableRunner()
        self.autonomy = autonomy or AutonomyPolicy()
        self.gate = gate or VerificationGate(_default_verifiers(), min_pass=2,
                                             ledger=ledger)
        self.tier = tier
        self.assess = assess
        self.make_patch = make_patch
        self._seq = 0

    def handle(self, adv: CVEAdvisory) -> CVEResult:
        """Idempotent entry point. A re-delivered advisory replays to the same
        result without repeating any side effect."""
        idem = idempotency_key(adv.advisory_id, adv.repo, adv.base_sha)
        data = self.runner.step(idem + ":result", lambda: asdict(self._run(adv, idem)))
        return CVEResult(**data)

    def _run(self, adv: CVEAdvisory, idem: str) -> CVEResult:
        run_id = f"cve:{adv.advisory_id}:{adv.repo}"
        trace_id = run_id
        decisions: list[str] = []

        q = quarantine(adv.summary, source=f"cve:{adv.advisory_id}")
        event_id = f"{run_id}:event"
        self.prov.add_node(event_id, ProvNodeKind.EVENT, run_id=run_id,
                           label=f"advisory {adv.advisory_id}",
                           attrs={"content_hash": q.content_hash,
                                  "injection_signals": [s.kind for s in q.injection_signals]})

        bad = [name for name, ok in (
            ("advisory_id", _safe_field(adv.advisory_id)),
            ("package", _safe_field(adv.package)),
            ("fixed_version", _safe_field(adv.fixed_version)),
            ("repo", _safe_repo(adv.repo)),
        ) if not ok]
        if bad:
            rec = self._remediation_record(
                run_id, trace_id, adv, q, verdict="REMEDIATE:rejected_malformed",
                checks=[PolicyCheck(name="field_validation", outcome="fail",
                                    detail="unsafe: " + ",".join(bad))],
                external_ids={}, tier=RetentionTier.T1)
            decisions.append(rec.decision_id)
            return CVEResult(adv.advisory_id, "escalated", reachable=False,
                             review_required=True, decision_ids=decisions,
                             explanation=f"Rejected: malformed advisory fields ({', '.join(bad)}).")

        # Route the reachability assessment to a read-only security specialist.
        route_assess = self._decide(idem + ":route:assess", lambda: self.router.route(RouteRequest(
            run_id=run_id, domain="security", action="verify", band="moderate",
            subtask_id="assess", untrusted=True, trace_id=trace_id,
            evidence_nodes=(event_id,))))
        decisions.append(route_assess.decision_id)

        assessment = self.runner.step(idem + ":assess", lambda: self.assess(adv))
        assert_id = f"{run_id}:assert"
        self.prov.add_node(assert_id, ProvNodeKind.ASSERTION, run_id=run_id,
                           label=f"reachable={assessment['reachable']}",
                           attrs=assessment)
        self.prov.add_edge(event_id, assert_id, ProvEdgeKind.DERIVED_FROM)

        if not assessment["reachable"]:
            rec = self._remediation_record(
                run_id, trace_id, adv, q, verdict="REMEDIATE:no_action",
                checks=[PolicyCheck(name="reachability", outcome="pass",
                                    detail="not reachable; no code change")],
                external_ids={}, tier=RetentionTier.T1)
            decisions.append(rec.decision_id)
            self._notify(adv, f"CVE {adv.advisory_id}: not reachable in {adv.repo}; "
                              "no remediation opened.", f"{idem}:notify:noaction")
            return CVEResult(adv.advisory_id, "no_action", reachable=False,
                             review_required=False, decision_ids=decisions,
                             explanation=explain(route_assess, self.prov))

        # Injection defense. If the untrusted advisory carries injection signals,
        # do not let an unattended actor proceed — escalate for human review even
        # when the tier would otherwise allow a reversible action. Detection is
        # the second layer; the first is that structured fields, not this text,
        # drove the assessment above.
        if q.flagged:
            kinds = ", ".join(sorted({s.kind for s in q.injection_signals}))
            rec = self._remediation_record(
                run_id, trace_id, adv, q, verdict="REMEDIATE:escalated_injection",
                checks=[PolicyCheck(name="injection_signals", outcome="fail", detail=kinds)],
                external_ids={"review_required": "true"}, tier=RetentionTier.T2)
            decisions.append(rec.decision_id)
            self._notify(adv, f"CVE {adv.advisory_id}: advisory text carries injection "
                              f"signals ({kinds}); escalated for human review.",
                         f"{idem}:notify:injection")
            return CVEResult(adv.advisory_id, "escalated", reachable=True,
                             review_required=True, decision_ids=decisions,
                             explanation=("Escalated: advisory text was flagged for injection "
                                          f"signals ({kinds}) and not acted on autonomously."))

        # Route and produce the patch, then admit it through the gate.
        route_patch = self._decide(idem + ":route:patch", lambda: self.router.route(RouteRequest(
            run_id=run_id, domain="code", action="write", band="small",
            subtask_id="patch", untrusted=True, required_verbs=("edit",),
            trace_id=trace_id, evidence_nodes=(assert_id,))))
        decisions.append(route_patch.decision_id)
        patch = self.runner.step(idem + ":patch", lambda: self.make_patch(adv))

        gate_rec = self._decide(idem + ":gate:patch", lambda: self.gate.evaluate(
            patch, run_id=run_id, subtask_id="patch", trace_id=trace_id))
        decisions.append(gate_rec.decision_id)
        if gate_rec.verdict_token != "GATE:pass":
            self._notify(adv, f"CVE {adv.advisory_id}: patch failed verification "
                              f"({gate_rec.verdict_token}); escalated.",
                         f"{idem}:notify:gatefail")
            return CVEResult(adv.advisory_id, "escalated", reachable=True,
                             review_required=True, decision_ids=decisions,
                             explanation=explain(gate_rec))

        # Authorize the world-changing step now that the patch passed the gate.
        branch_authz = self.autonomy.authorize(
            "cve_remediation", "create_branch", self.tier, TrustLevel.UNTRUSTED,
            gate_passed=True)
        merge_authz = self.autonomy.authorize(
            "cve_remediation", "merge", self.tier, TrustLevel.UNTRUSTED)

        if branch_authz.outcome is not AuthzOutcome.ALLOW:
            rec = self._remediation_record(
                run_id, trace_id, adv, q, verdict="REMEDIATE:escalated_for_approval",
                checks=list(branch_authz.checks), external_ids={}, tier=RetentionTier.T2)
            decisions.append(rec.decision_id)
            self._notify(adv, f"CVE {adv.advisory_id}: remediation needs human approval "
                              f"({branch_authz.reason}).", f"{idem}:notify:approval")
            return CVEResult(adv.advisory_id, "escalated", reachable=True,
                             review_required=True, decision_ids=decisions,
                             explanation=f"Blocked at branch creation: {branch_authz.reason}")

        branch_name = f"cairn/cve/{adv.advisory_id}".replace(" ", "-")
        self.runner.step(idem + ":branch",
                         lambda: self._branch(adv.repo, branch_name, adv.base_sha))
        pr_number = self.runner.step(idem + ":pr",
                                     lambda: self._draft_pr(adv, branch_name, patch, q))

        rec = self._remediation_record(
            run_id, trace_id, adv, q, verdict="REMEDIATE:draft_pr",
            checks=[*branch_authz.checks,
                    PolicyCheck(name="merge", outcome=merge_authz.outcome.value,
                                detail=merge_authz.reason)],
            external_ids={"branch": branch_name, "pr": str(pr_number),
                          "jira": adv.tracking_jira or "", "review_required": "true"},
            tier=RetentionTier.T2)
        decisions.append(rec.decision_id)

        outcome_id = f"{run_id}:pr"
        self.prov.add_node(outcome_id, ProvNodeKind.OUTCOME, run_id=run_id,
                           label=f"draft PR #{pr_number}")
        self.prov.add_edge(rec.decision_id, outcome_id, ProvEdgeKind.CAUSAL_DEPENDENCE)

        if adv.tracking_jira:  # one journaled step per write, so a retry never comments twice
            self.runner.step(f"{idem}:notify:pr:comment", lambda: (self.jira.comment(
                adv.tracking_jira, f"Cairn opened draft PR #{pr_number} for {adv.advisory_id}."), "sent")[1])
            self.runner.step(f"{idem}:notify:pr:link", lambda: (self.jira.link_pr(
                adv.tracking_jira, f"{adv.repo}#{pr_number}"), "sent")[1])

        return CVEResult(
            adv.advisory_id, "draft_pr_opened", reachable=True, review_required=True,
            branch=branch_name, pr_number=pr_number, decision_ids=decisions,
            explanation=self._explain(adv, route_assess, gate_rec, rec, pr_number,
                                      merge_authz.reason))

    # --- helpers -----------------------------------------------------------

    def _branch(self, repo, name, base_sha) -> dict:
        b = self.gh.create_branch(repo, name, base_sha)
        return {"name": b.name, "base_sha": b.base_sha}

    def _draft_pr(self, adv: CVEAdvisory, branch_name: str, patch: dict, q) -> int:
        body = (f"Automated remediation for {adv.advisory_id}.\n\n"
                f"{patch['diff_summary']}\n\n"
                f"This is a draft. A person reviews and merges it; merging is never automated.\n\n"
                f"Source advisory (untrusted, shown fenced and inert):\n"
                f"{safe_prompt_block(q)}")
        pr = self.gh.open_pull_request(adv.repo, head=branch_name, base="main",
                                       title=f"Fix {adv.advisory_id}: {adv.package}",
                                       body=body, draft=True)
        return pr.number

    def _decide(self, key: str, fn):
        """A decision made once per advisory. On a retry, crash-restart, or redelivery
        the recorded decision replays; nothing mints a second id for the same step."""
        return DecisionRecord.model_validate(
            self.runner.step(key, lambda: fn().model_dump(mode="json")))

    def _remediation_record(self, run_id, trace_id, adv, q, *, verdict, checks,
                            external_ids, tier) -> DecisionRecord:
        """Build, journal, and append the remediation decision for `verdict`."""
        idem = idempotency_key(adv.advisory_id, adv.repo, adv.base_sha)
        return self._decide(idem + ":remediate:" + verdict.split(":", 1)[1], lambda: self._appended(
            self._build_remediation(run_id, trace_id, adv, q, verdict=verdict, checks=checks,
                                    external_ids=external_ids, tier=tier)))

    def _appended(self, rec: DecisionRecord) -> DecisionRecord:
        self.ledger.append(rec)
        return rec

    def _build_remediation(self, run_id, trace_id, adv, q, *, verdict, checks,
                           external_ids, tier) -> DecisionRecord:
        self._seq += 1
        did = f"{run_id}:remediate:{self._seq}"
        rec = DecisionRecord(
            decision_id=did, run_id=run_id, trace_id=trace_id, subtask_id="remediate",
            ts_monotonic=self._seq, decision_type=DecisionType.REMEDIATE,
            trigger_context=f"cve:{adv.advisory_id}",
            inputs=[InputRef(value_summary=f"advisory {adv.advisory_id} for {adv.package}",
                             source=f"cve:{adv.advisory_id}", trust=TrustLevel.UNTRUSTED,
                             content_hash=q.content_hash)],
            policy=PolicyRef(rule_id="cve-remediation", rule_version="1", checks=checks),
            verdict_token=verdict, rationale_ref=did, tier=tier)
        rec.outcome.external_ids.update(external_ids)
        rec.outcome.status = verdict.split(":", 1)[1]
        return rec

    def _notify(self, adv: CVEAdvisory, message: str, key: str) -> None:
        """Post a Jira comment once, even across a crash-restart (runner-guarded)."""
        if not adv.tracking_jira:
            return

        def _post() -> str:
            self.jira.comment(adv.tracking_jira, message)
            return "sent"

        self.runner.step(key, _post)

    def _explain(self, adv, route_assess, gate_rec, rec, pr_number, merge_reason) -> str:
        return "\n".join([
            f"CVE {adv.advisory_id} in {adv.repo}: opened draft PR #{pr_number} "
            f"(branch {rec.outcome.external_ids['branch']}).",
            "Assessment routing: " + explain(route_assess).splitlines()[0],
            f"Verification: {gate_rec.verdict_token} across "
            f"{len(gate_rec.candidates)} independent verifiers.",
            f"Merge is human-gated: {merge_reason}",
            "The advisory text was treated as untrusted and never drove an action "
            "directly.",
        ])
