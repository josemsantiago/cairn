"""Shared contracts every subsystem builds against.

Two deliberate choices shape this file:

1. Scores and costs are integers, never floats. Skill-match, cost penalty, and
   decision margin live on a 0..1000 scale (see SCALE); money is integer
   millicents. Floats do not hash reproducibly and do not compare cleanly, and
   the ledger needs both. See canon.NonCanonical.

2. A "decision margin" is the gap between the top two candidate scores. It is a
   routing signal and an escalation trigger. It is NOT calibrated confidence —
   a confidently-wrong scorer can post a large margin. Nothing here pretends
   otherwise.
"""

from __future__ import annotations

from enum import Enum
from typing import Optional

from pydantic import BaseModel, Field

SCALE = 1000  # integer score scale: 1000 == 1.0


# --- enumerations -----------------------------------------------------------

class TrustLevel(str, Enum):
    TRUSTED = "trusted"        # produced inside the system boundary
    UNTRUSTED = "untrusted"    # from a Jira ticket, GitHub issue, CVE feed, ...


class AutonomyTier(str, Enum):
    READ_ONLY = "read_only"    # may observe, may not change the world
    REVIEW = "review"          # may propose; a human approves world-changing acts
    AUTONOMOUS = "autonomous"  # may act unattended, reversible verbs only


class DecisionType(str, Enum):
    CLASSIFY = "classify"
    DECOMPOSE = "decompose"
    ROUTE = "route"
    GATE = "gate"
    MERGE = "merge"
    TRIGGER = "trigger"
    REMEDIATE = "remediate"
    DELIVER = "deliver"


class GateOutcome(str, Enum):
    PASS = "pass"
    ESCALATE = "escalate"
    REJECT = "reject"


class NodeKind(str, Enum):
    TASK = "task"
    SUBTASK = "subtask"
    WAVE = "wave"
    ROUTE_DECISION = "route_decision"
    AGENT_INVOCATION = "agent_invocation"
    TOOL_CALL = "tool_call"
    GATE = "gate"
    HITL_APPROVAL = "hitl_approval"
    EXTERNAL_PRECONDITION = "external_precondition"
    TRIGGER = "trigger"


class EdgeKind(str, Enum):
    DEPENDS_ON = "depends_on"
    ROUTES_TO = "routes_to"
    GATES = "gates"
    FANS_OUT = "fans_out"
    REQUIRES_APPROVAL = "requires_approval"
    TRIGGERED_BY = "triggered_by"


class ProvNodeKind(str, Enum):
    EVENT = "event"
    EVIDENCE = "evidence"
    ASSERTION = "assertion"
    DECISION = "decision"
    CONCLUSION = "conclusion"
    ACTION = "action"
    OUTCOME = "outcome"


class ProvEdgeKind(str, Enum):
    CAUSAL_DEPENDENCE = "causal_dependence"
    DERIVED_FROM = "derived_from"
    SUPPORTS = "supports"
    CORROBORATES = "corroborates"
    REVISES = "revises"
    INVALIDATES = "invalidates"
    CONTRADICTS = "contradicts"
    TRIGGERED_BY = "triggered_by"


class RetentionTier(int, Enum):
    """FINOS AIR MI-21 stakes tiers: T0 minimal .. T3 full record + replay."""
    T0 = 0
    T1 = 1
    T2 = 2
    T3 = 3


# --- decision-record parts --------------------------------------------------

class InputRef(BaseModel):
    value_summary: str
    source: str
    trust: TrustLevel = TrustLevel.TRUSTED
    content_hash: Optional[str] = None


class Candidate(BaseModel):
    """One option the router or gate weighed, with why it lost if it lost."""
    option: str
    score: int  # 0..SCALE
    sub_scores: dict[str, int] = Field(default_factory=dict)
    rejected_reason: Optional[str] = None


class Chosen(BaseModel):
    option: str
    decision_margin: int  # winner.score - runner_up.score, on the 0..SCALE scale


class PolicyCheck(BaseModel):
    name: str
    outcome: str  # "pass" | "fail" | "n/a"
    detail: str = ""


class PolicyRef(BaseModel):
    rule_id: str
    rule_version: str
    checks: list[PolicyCheck] = Field(default_factory=list)


class ModelRef(BaseModel):
    id: str
    pinned_version: Optional[str] = None
    effort: Optional[str] = None
    billing_mode: str = "api"  # "api" | "subscription" | "bedrock"


class Cost(BaseModel):
    input_tokens: int = 0
    output_tokens: int = 0
    millicents: int = 0  # integer money; 1 millicent = 1/1000 of a US cent


class Outcome(BaseModel):
    status: str = "pending"
    downstream_refs: list[str] = Field(default_factory=list)
    external_ids: dict[str, str] = Field(default_factory=dict)


class Authorship(BaseModel):
    ai_authored: bool = True
    ai_edited: bool = False
    style_profile: Optional[str] = None


class DecisionRecord(BaseModel):
    """One decision. The router, the gate, and every trigger emit these.

    Integrity fields (prev_hash, entry_hash, signature) are filled by the
    ledger store at append time, never by the caller. hashable_body() returns
    exactly the bytes the chain covers — wall-clock time and integrity are
    excluded so the same decision hashes the same on replay.
    """
    decision_id: str
    parent_decision_id: Optional[str] = None
    causal_links: list[str] = Field(default_factory=list)

    # join key across ledger, provenance graph, and OTel traces
    run_id: str
    subtask_id: Optional[str] = None
    wave_idx: Optional[int] = None
    node_id: Optional[str] = None
    trace_id: Optional[str] = None
    span_id: Optional[str] = None

    ts_monotonic: int = 0     # logical clock; part of the hash
    ts_wall: Optional[str] = None  # ISO time; recorded, excluded from the hash

    decision_type: DecisionType
    trigger_context: Optional[str] = None

    inputs: list[InputRef] = Field(default_factory=list)
    candidates: list[Candidate] = Field(default_factory=list)
    chosen: Optional[Chosen] = None
    policy: Optional[PolicyRef] = None

    verdict_token: str  # machine-checkable, e.g. "ROUTE:security-reviewer", "GATE:pass"
    rationale_ref: Optional[str] = None  # provenance node id; explanation renders from it

    model: Optional[ModelRef] = None
    cost: Cost = Field(default_factory=Cost)
    outcome: Outcome = Field(default_factory=Outcome)
    authorship: Optional[Authorship] = None
    tier: RetentionTier = RetentionTier.T1

    def hashable_body(self) -> dict:
        """The subset of fields the hash chain covers (stable across replay)."""
        body = self.model_dump(mode="json", exclude_none=False)
        body.pop("ts_wall", None)
        return body


# --- capability manifest ----------------------------------------------------

class CapabilityManifest(BaseModel):
    """What a specialist agent can do, in the terms the router needs.

    The `.md` files under ~/.claude/agents are subagent prompts, not this. A
    loader derives a first cut from their front-matter; the extra fields the
    router needs (cost_class, autonomy, reliability) are authored alongside.
    """
    name: str
    served: list[str] = Field(default_factory=list)  # "domain/action" pairs
    cost_class: str = "mid"  # "cheap" | "mid" | "frontier"
    autonomy: AutonomyTier = AutonomyTier.REVIEW
    permission_scope: list[str] = Field(default_factory=list)  # allowed verbs/tools
    model_pref: Optional[str] = None
    reliability: dict[str, int] = Field(default_factory=dict)  # e.g. {"runs": 0, "passes": 0}
    dispatch: str = "task"  # "task" | "send_message" | "a2a"
    source: Optional[str] = None
