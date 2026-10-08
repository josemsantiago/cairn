"""The autonomy boundary: what an agent may do without a human in the loop.

Detection (cairn.security.quarantine) flags risk; this module is the actual
gate. Every verb that changes something outside the conversation — a branch, a
PR, a ticket, a deployed artifact — must clear `authorize` before it runs. The
rules are deliberately more conservative than any single tier or trust level
would suggest on its own, because the two combine multiplicatively: an
autonomous agent acting on untrusted input is the lethal-trifecta case this
whole module exists to stop.

Rules, in force order. The verification gate, draft-only pull requests, and the
signed ledger already stand between an agent and the codebase, so reversible
steps that deliver checked work do not need a person as well:
1. READ_ONLY tier may never perform a world-changing verb.
2. merge / deploy / delete / install (and their families) are never autonomous.
   Untrusted input asking for one is denied; trusted input needs a human.
3. A reversible verb (branch, push to a new branch, draft PR, comment, label) is
   allowed once the work it delivers has passed the gate, in REVIEW or
   AUTONOMOUS tier, whatever the input's trust.
4. Before the gate, AUTONOMOUS tier may still take reversible steps; REVIEW
   tier needs a human.
5. Anything else world-changing, including unknown verbs, needs a human.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum

from ..errors import PolicyDenied
from ..types import AutonomyTier, PolicyCheck, TrustLevel

# Verbs that only observe. The boundary fails CLOSED: anything not on this
# allowlist is treated as world-changing, so a renamed or unforeseen verb
# (squash_merge, delete_branch, force_push) is gated rather than waved through.
BENIGN: frozenset[str] = frozenset({
    "read", "scan", "probe", "list", "get", "fetch", "inspect", "observe",
    "analyze", "search", "view", "describe", "diff", "status",
})

# Known world-changing verbs — kept for clarity and the `verb_known` check.
WORLD_CHANGING: frozenset[str] = frozenset({
    "create_branch", "open_pr", "open_pr_draft", "push", "merge", "comment",
    "transition", "deploy", "install", "delete", "close_pr", "approve_pr",
    "label", "assign", "tag_release",
})

# Verbs cheap enough to undo: a branch can be deleted, a draft closed, a comment
# edited. "push" means pushing a new branch, never force-pushing a shared one.
REVERSIBLE_ALLOWLIST: frozenset[str] = frozenset(
    {"create_branch", "push", "open_pr_draft", "comment", "label"})

# Verbs a human must always approve, by exact name OR family substring, so
# squash_merge / rebase_merge / delete_branch / force_deploy are all caught.
NEVER_AUTONOMOUS: frozenset[str] = frozenset({"merge", "deploy", "delete", "install"})
NEVER_AUTONOMOUS_FAMILIES: tuple[str, ...] = (
    "merge", "deploy", "install", "delete", "publish", "release", "destroy", "drop",
)


def _never_autonomous(verb: str) -> bool:
    return verb in NEVER_AUTONOMOUS or any(f in verb for f in NEVER_AUTONOMOUS_FAMILIES)


class AuthzOutcome(str, Enum):
    ALLOW = "allow"
    REQUIRE_APPROVAL = "require_approval"
    DENY = "deny"


@dataclass(frozen=True)
class Decision:
    action: str
    verb: str
    outcome: AuthzOutcome
    reason: str
    checks: tuple[PolicyCheck, ...] = field(default_factory=tuple)

    @property
    def allowed(self) -> bool:
        return self.outcome is AuthzOutcome.ALLOW


class AutonomyPolicy:
    """Stateless; one instance is enough for a whole process."""

    def authorize(
        self, action: str, verb: str, tier: AutonomyTier, trust: TrustLevel,
        gate_passed: bool = False,
    ) -> Decision:
        verb = verb.strip().lower()
        if verb in BENIGN:
            checks = (PolicyCheck(name="world_changing_verb", outcome="n/a",
                                   detail=f"{verb} is read-only"),)
            return Decision(action, verb, AuthzOutcome.ALLOW, "read-only verb", checks)

        never = _never_autonomous(verb)
        known = verb in WORLD_CHANGING
        checks = [
            PolicyCheck(name="world_changing_verb", outcome="fail", detail=verb),
            PolicyCheck(name="verb_known", outcome="pass" if known else "fail",
                        detail="recognized" if known
                        else "unrecognized; treated as world-changing"),
            PolicyCheck(name="tier", outcome="pass", detail=tier.value),
            PolicyCheck(name="trust", outcome="pass" if trust is TrustLevel.TRUSTED else "fail",
                        detail=trust.value),
            PolicyCheck(name="never_autonomous",
                        outcome="fail" if never else "n/a", detail=verb),
            PolicyCheck(name="gate", outcome="pass" if gate_passed else "n/a"),
        ]

        if tier is AutonomyTier.READ_ONLY:
            return Decision(action, verb, AuthzOutcome.DENY,
                             "read_only tier cannot perform world-changing actions",
                             tuple(checks))

        if never:
            if trust is TrustLevel.UNTRUSTED:
                return Decision(action, verb, AuthzOutcome.DENY,
                                 f"{verb} on untrusted input is never allowed",
                                 tuple(checks))
            return Decision(action, verb, AuthzOutcome.REQUIRE_APPROVAL,
                             f"{verb} is never autonomous; a human must approve",
                             tuple(checks))

        if verb in REVERSIBLE_ALLOWLIST:
            if gate_passed:
                return Decision(action, verb, AuthzOutcome.ALLOW,
                                 "reversible step delivering work that passed the gate",
                                 tuple(checks))
            if tier is AutonomyTier.AUTONOMOUS:
                return Decision(action, verb, AuthzOutcome.ALLOW,
                                 "autonomous tier, reversible verb", tuple(checks))
            return Decision(action, verb, AuthzOutcome.REQUIRE_APPROVAL,
                             "review tier needs the gate to pass before a reversible step",
                             tuple(checks))

        return Decision(action, verb, AuthzOutcome.REQUIRE_APPROVAL,
                         f"{verb} is not a reversible step; a human must approve",
                         tuple(checks))


def enforce(
    action: str, verb: str, tier: AutonomyTier, trust: TrustLevel,
    policy: AutonomyPolicy | None = None, gate_passed: bool = False,
) -> Decision:
    """Authorize, raising PolicyDenied on a deny outcome.

    A require_approval outcome is returned, not raised — the caller routes it
    to a human (e.g. a HITL_APPROVAL node) rather than treating it as an error.
    """
    decision = (policy or AutonomyPolicy()).authorize(action, verb, tier, trust, gate_passed)
    if decision.outcome is AuthzOutcome.DENY:
        raise PolicyDenied(f"{action}: {decision.reason}")
    return decision
