"""The autonomy boundary: what an agent may do without a human in the loop.

Detection (cairn.security.quarantine) flags risk; this module is the actual
gate. Every verb that changes something outside the conversation — a branch, a
PR, a ticket, a deployed artifact — must clear `authorize` before it runs. The
rules are deliberately more conservative than any single tier or trust level
would suggest on its own, because the two combine multiplicatively: an
autonomous agent acting on untrusted input is the lethal-trifecta case this
whole module exists to stop.

Hard rules, in force order:
1. READ_ONLY tier may never perform a world-changing verb.
2. merge / deploy / delete / install are never autonomous, full stop. Untrusted
   input asking for one of these is denied outright; trusted input still needs
   a human (require_approval).
3. Untrusted input driving any other world-changing verb needs a human, unless
   the tier is explicitly AUTONOMOUS and the verb is on the reversible
   allowlist (create_branch, open_pr_draft, comment) — those are cheap to undo.
4. Trusted input under AUTONOMOUS tier is allowed only for the same reversible
   allowlist; anything else world-changing still needs a human.
5. REVIEW tier always needs a human for world-changing verbs, trusted or not.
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

# Verbs cheap enough to undo that an AUTONOMOUS agent may perform them
# unattended even on untrusted input.
REVERSIBLE_ALLOWLIST: frozenset[str] = frozenset({"create_branch", "open_pr_draft", "comment"})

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

        reversible = verb in REVERSIBLE_ALLOWLIST
        if tier is AutonomyTier.AUTONOMOUS and reversible:
            return Decision(action, verb, AuthzOutcome.ALLOW,
                             "autonomous tier, reversible verb", tuple(checks))

        if trust is TrustLevel.UNTRUSTED:
            return Decision(action, verb, AuthzOutcome.REQUIRE_APPROVAL,
                             "untrusted input driving a world-changing verb requires approval",
                             tuple(checks))

        if tier is AutonomyTier.AUTONOMOUS:
            return Decision(action, verb, AuthzOutcome.REQUIRE_APPROVAL,
                             f"{verb} is not on the autonomous-tier reversible allowlist",
                             tuple(checks))

        return Decision(action, verb, AuthzOutcome.REQUIRE_APPROVAL,
                         "review tier requires human approval for world-changing actions",
                         tuple(checks))


def enforce(
    action: str, verb: str, tier: AutonomyTier, trust: TrustLevel,
    policy: AutonomyPolicy | None = None,
) -> Decision:
    """Authorize, raising PolicyDenied on a deny outcome.

    A require_approval outcome is returned, not raised — the caller routes it
    to a human (e.g. a HITL_APPROVAL node) rather than treating it as an error.
    """
    decision = (policy or AutonomyPolicy()).authorize(action, verb, tier, trust)
    if decision.outcome is AuthzOutcome.DENY:
        raise PolicyDenied(f"{action}: {decision.reason}")
    return decision
