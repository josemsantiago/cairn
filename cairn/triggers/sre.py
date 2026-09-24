"""SRE trigger: a scheduled SLO check that verifies, records, and escalates.

The second trigger, built on the same spine as the CVE flow. A cron event fires a
check; a read-only SRE specialist is routed the verification; a pluggable probe
returns the measurement; a healthy result is logged and noted on the tracking
ticket; a breach opens a Jira incident (idempotently) and records it. No world
state changes without a human beyond the incident note, which is why the SRE role
is read-only.

The probe is injected. The default is deterministic for tests; production passes a
probe that runs real read-only checks (a metrics query, a synthetic request).
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Callable, Optional

from ..durable import DurableRunner, idempotency_key
from ..ledger import Ledger, ProvenanceGraph
from ..router import RouteRequest, Router
from ..types import (
    DecisionRecord, DecisionType, InputRef, PolicyCheck, PolicyRef, ProvEdgeKind,
    ProvNodeKind, RetentionTier, TrustLevel,
)


@dataclass(frozen=True)
class SLOCheck:
    check_id: str
    name: str
    service: str
    date: str                       # passed in, so a run is idempotent per day
    jira_ticket: Optional[str] = None
    healthy_hint: Optional[bool] = None


@dataclass
class SREResult:
    check_id: str
    healthy: bool
    action: str                     # verified | incident_opened
    incident_key: Optional[str] = None
    decision_ids: list[str] = field(default_factory=list)
    explanation: str = ""


def _default_probe(check: SLOCheck) -> dict:
    healthy = True if check.healthy_hint is None else check.healthy_hint
    return {"healthy": healthy, "metric": "p99_latency_ms",
            "detail": f"{check.service} {'within' if healthy else 'over'} SLO"}


class SREHandler:
    def __init__(
        self,
        *,
        jira,
        ledger: Ledger,
        provenance: ProvenanceGraph,
        router: Router,
        runner: Optional[DurableRunner] = None,
        probe: Callable[[SLOCheck], dict] = _default_probe,
    ) -> None:
        self.jira = jira
        self.ledger = ledger
        self.prov = provenance
        self.router = router
        self.runner = runner or DurableRunner()
        self.probe = probe
        self._seq = 0

    def handle(self, check: SLOCheck) -> SREResult:
        run_id = f"sre:{check.check_id}:{check.date}"
        idem = idempotency_key(check.check_id, check.date)
        decisions: list[str] = []

        event_id = f"{run_id}:event"
        self.prov.add_node(event_id, ProvNodeKind.EVENT, run_id=run_id,
                           label=f"SLO check {check.name}")
        route = self.router.route(RouteRequest(
            run_id=run_id, domain="sre", action="verify", band="small",
            subtask_id="verify", trace_id=run_id, evidence_nodes=(event_id,)))
        decisions.append(route.decision_id)

        result = self.runner.step(idem + ":probe", lambda: self.probe(check))
        assert_id = f"{run_id}:assert"
        self.prov.add_node(assert_id, ProvNodeKind.ASSERTION, run_id=run_id,
                           label=f"healthy={result['healthy']}", attrs=result)
        self.prov.add_edge(event_id, assert_id, ProvEdgeKind.DERIVED_FROM)

        if result["healthy"]:
            rec = self._record(run_id, check, verdict="VERIFY:pass",
                               checks=[PolicyCheck(name="slo", outcome="pass",
                                                   detail=result["detail"])],
                               external_ids={}, tier=RetentionTier.T1)
            self.ledger.append(rec)
            decisions.append(rec.decision_id)
            if check.jira_ticket:
                self.runner.step(idem + ":note", lambda: self._note(check, result))
            return SREResult(check.check_id, True, "verified", decision_ids=decisions,
                             explanation=f"{check.name}: {result['detail']}; within SLO.")

        incident = None
        if check.jira_ticket:
            incident = self.runner.step(idem + ":incident",
                                        lambda: self._open_incident(check, result))
        rec = self._record(run_id, check, verdict="REMEDIATE:incident_opened",
                           checks=[PolicyCheck(name="slo", outcome="fail",
                                               detail=result["detail"])],
                           external_ids={"incident": incident or "",
                                         "review_required": "true"},
                           tier=RetentionTier.T2)
        self.ledger.append(rec)
        decisions.append(rec.decision_id)
        outcome_id = f"{run_id}:incident"
        self.prov.add_node(outcome_id, ProvNodeKind.OUTCOME, run_id=run_id,
                           label=f"incident {incident}")
        self.prov.add_edge(rec.decision_id, outcome_id, ProvEdgeKind.CAUSAL_DEPENDENCE)
        return SREResult(check.check_id, False, "incident_opened", incident_key=incident,
                         decision_ids=decisions,
                         explanation=f"{check.name}: {result['detail']}; opened incident "
                                     f"{incident}. A human owns remediation.")

    def as_dict_handler(self):
        """A trigger handler for the bus: takes an Event, returns a JSON dict."""
        def _run(event):
            payload = event.payload
            return asdict(self.handle(SLOCheck(**payload)))
        return _run

    def _note(self, check: SLOCheck, result: dict) -> str:
        self.jira.comment(check.jira_ticket,
                          f"SLO {check.name} healthy: {result['detail']}.")
        return "noted"

    def _open_incident(self, check: SLOCheck, result: dict) -> str:
        sub = self.jira.create_subtask(check.jira_ticket,
                                       f"SLO breach: {check.name} — {result['detail']}")
        return sub.key

    def _record(self, run_id, check, *, verdict, checks, external_ids, tier):
        self._seq += 1
        did = f"{run_id}:decide:{self._seq}"
        rec = DecisionRecord(
            decision_id=did, run_id=run_id, trace_id=run_id, subtask_id="verify",
            ts_monotonic=self._seq, decision_type=DecisionType.REMEDIATE,
            trigger_context=f"sre:{check.check_id}",
            inputs=[InputRef(value_summary=f"SLO {check.name} for {check.service}",
                             source=f"sre:{check.check_id}", trust=TrustLevel.TRUSTED)],
            policy=PolicyRef(rule_id="sre-slo", rule_version="1", checks=checks),
            verdict_token=verdict, rationale_ref=did, tier=tier)
        rec.outcome.external_ids.update(external_ids)
        rec.outcome.status = verdict.split(":", 1)[1]
        return rec
