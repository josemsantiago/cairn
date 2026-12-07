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

import re
from dataclasses import asdict, dataclass, field
from typing import Callable, Optional

from ..durable import DurableRunner, idempotency_key
from ..ledger import Ledger, ProvenanceGraph
from ..router import RouteRequest, Router
from ..security import quarantine
from ..retry import http_transient, retry_call
from ..types import (
    DecisionRecord, DecisionType, InputRef, PolicyCheck, PolicyRef, ProvEdgeKind,
    ProvNodeKind, RetentionTier, TrustLevel,
)

# Ids that flow into run ids and API paths get a strict charset; the human-facing
# `name` is free text and is quarantined instead of charset-checked.
_SAFE_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._\-]{0,127}$")
_JIRA_KEY = re.compile(r"^[A-Z][A-Z0-9]+-\d+$")


def _safe_id(value: str) -> bool:
    return bool(value) and ".." not in value and bool(_SAFE_ID.match(value))


@dataclass(frozen=True)
class SLOCheck:
    check_id: str
    name: str
    service: str
    date: str                       # passed in, so a run is idempotent per day
    jira_ticket: Optional[str] = None
    healthy_hint: Optional[bool] = None
    untrusted: bool = False         # True when the check came from a webhook, etc.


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
        trust = TrustLevel.UNTRUSTED if check.untrusted else TrustLevel.TRUSTED

        # Validate the ids that become run ids and API paths; the human name is
        # free text, so it is quarantined rather than charset-checked.
        q = quarantine(check.name, source=f"sre:{check.check_id}")
        bad = [n for n, ok in (
            ("check_id", _safe_id(check.check_id)),
            ("service", _safe_id(check.service)),
            ("date", _safe_id(check.date)),
            ("jira_ticket", check.jira_ticket is None
             or bool(_JIRA_KEY.match(check.jira_ticket)))) if not ok]
        if bad:
            rec = self._record(run_id, check, verdict="REMEDIATE:rejected_malformed",
                               checks=[PolicyCheck(name="field_validation", outcome="fail",
                                                   detail=",".join(bad))],
                               external_ids={}, tier=RetentionTier.T1, trust=trust)
            decisions.append(rec.decision_id)
            return SREResult(check.check_id, False, "escalated", decision_ids=decisions,
                             explanation=f"Rejected: malformed check fields ({', '.join(bad)}).")

        # Untrusted check text carrying injection signals never drives an action.
        if check.untrusted and q.flagged:
            kinds = ", ".join(sorted({s.kind for s in q.injection_signals}))
            rec = self._record(run_id, check, verdict="REMEDIATE:escalated_injection",
                               checks=[PolicyCheck(name="injection_signals",
                                                   outcome="fail", detail=kinds)],
                               external_ids={"review_required": "true"},
                               tier=RetentionTier.T2, trust=trust)
            decisions.append(rec.decision_id)
            return SREResult(check.check_id, False, "escalated", decision_ids=decisions,
                             explanation=f"Escalated: check text flagged for injection ({kinds}).")

        event_id = f"{run_id}:event"
        self.prov.add_node(event_id, ProvNodeKind.EVENT, run_id=run_id,
                           label=f"SLO check {check.check_id}")
        route = self._decide(idem + ":route:verify", lambda: self.router.route(RouteRequest(
            run_id=run_id, domain="sre", action="verify", band="small",
            subtask_id="verify", trace_id=run_id, untrusted=check.untrusted,
            evidence_nodes=(event_id,))))
        decisions.append(route.decision_id)

        # A probe that times out is retried before anything is declared breached.
        result = self.runner.step(idem + ":probe",
                                  lambda: retry_call(lambda: self.probe(check), transient=http_transient))
        assert_id = f"{run_id}:assert"
        self.prov.add_node(assert_id, ProvNodeKind.ASSERTION, run_id=run_id,
                           label=f"healthy={result['healthy']}", attrs=result)
        self.prov.add_edge(event_id, assert_id, ProvEdgeKind.DERIVED_FROM)

        if result["healthy"]:
            rec = self._record(run_id, check, verdict="VERIFY:pass",
                               checks=[PolicyCheck(name="slo", outcome="pass",
                                                   detail=result["detail"])],
                               external_ids={}, tier=RetentionTier.T1, trust=trust)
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
                           tier=RetentionTier.T2, trust=trust)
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
        """A trigger handler for the bus: Event -> JSON dict.

        Bus-delivered checks default to untrusted (a webhook is external). A
        malformed payload is recorded as a rejection, not raised into the bus.
        """
        def _run(event):
            try:
                check = SLOCheck(**{"untrusted": True, **event.payload})
            except TypeError as exc:
                return self._reject_payload(event.payload, str(exc))
            return asdict(self.handle(check))
        return _run

    def _reject_payload(self, payload: dict, reason: str) -> dict:
        cid = str(payload.get("check_id", "unknown"))
        run_id = f"sre:{cid}:malformed"
        self._seq += 1
        did = f"{run_id}:reject:{self._seq}"
        rec = DecisionRecord(
            decision_id=did, run_id=run_id, ts_monotonic=self._seq,
            decision_type=DecisionType.REMEDIATE, trigger_context=f"sre:{cid}",
            verdict_token="REMEDIATE:rejected_malformed", rationale_ref=did,
            policy=PolicyRef(rule_id="sre-slo", rule_version="1",
                             checks=[PolicyCheck(name="payload", outcome="fail",
                                                 detail=reason[:120])]),
            tier=RetentionTier.T1)
        self.ledger.append(rec)
        return asdict(SREResult(cid, False, "escalated",
                                explanation="Rejected: malformed SLO check payload."))

    def _note(self, check: SLOCheck, result: dict) -> str:
        self.jira.comment(check.jira_ticket,
                          f"SLO {check.name} healthy: {result['detail']}.")
        return "noted"

    def _open_incident(self, check: SLOCheck, result: dict) -> str:
        sub = self.jira.create_subtask(check.jira_ticket,
                                       f"SLO breach: {check.name} — {result['detail']}")
        return sub.key

    def _decide(self, key: str, fn):
        """A decision made once per check and day; a retry or redelivery replays it."""
        return DecisionRecord.model_validate(
            self.runner.step(key, lambda: fn().model_dump(mode="json")))

    def _record(self, run_id, check, *, verdict, checks, external_ids, tier,
                trust=TrustLevel.TRUSTED):
        """Build, journal, and append the decision for `verdict`."""
        idem = idempotency_key(check.check_id, check.date)
        return self._decide(idem + ":decide:" + verdict.split(":", 1)[1], lambda: self._appended(
            self._build(run_id, check, verdict=verdict, checks=checks, external_ids=external_ids,
                        tier=tier, trust=trust)))

    def _appended(self, rec: DecisionRecord) -> DecisionRecord:
        self.ledger.append(rec)
        return rec

    def _build(self, run_id, check, *, verdict, checks, external_ids, tier,
               trust=TrustLevel.TRUSTED):
        self._seq += 1
        did = f"{run_id}:decide:{self._seq}"
        rec = DecisionRecord(
            decision_id=did, run_id=run_id, trace_id=run_id, subtask_id="verify",
            ts_monotonic=self._seq, decision_type=DecisionType.REMEDIATE,
            trigger_context=f"sre:{check.check_id}",
            inputs=[InputRef(value_summary=f"SLO {check.check_id} for {check.service}",
                             source=f"sre:{check.check_id}", trust=trust)],
            policy=PolicyRef(rule_id="sre-slo", rule_version="1", checks=checks),
            verdict_token=verdict, rationale_ref=did, tier=tier)
        rec.outcome.external_ids.update(external_ids)
        rec.outcome.status = verdict.split(":", 1)[1]
        return rec
