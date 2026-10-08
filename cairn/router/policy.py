"""The routing policy: a versioned, diffable table. Data, not code.

A rule matches on (domain, optional action, optional difficulty band) and lists
ranked candidate specs. Same policy version + same inputs -> same route, because
the whole thing is a pure lookup with no model in the loop. When you change a
rule you bump `version`, and the ledger records which version decided each route
— so a routing change is as reviewable as a code change.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional


@dataclass(frozen=True)
class CandidateSpec:
    agent: str
    model: str
    effort: str = "medium"
    token_budget: int = 60_000
    cost_class: str = "mid"  # "cheap" | "mid" | "frontier"


@dataclass(frozen=True)
class Rule:
    rule_id: str
    domain: str
    candidates: tuple[CandidateSpec, ...]
    action: Optional[str] = None
    band: Optional[str] = None

    def matches(self, domain: str, action: str, band: str) -> bool:
        return (
            self.domain == domain
            and (self.action is None or self.action == action)
            and (self.band is None or self.band == band)
        )


@dataclass(frozen=True)
class Policy:
    version: str
    rules: tuple[Rule, ...]
    fallback: Optional[Rule] = None

    def select(self, domain: str, action: str, band: str) -> Optional[Rule]:
        """First matching rule wins; more specific rules should come first."""
        best: Optional[Rule] = None
        best_specificity = -1
        for r in self.rules:
            if r.matches(domain, action, band):
                spec = (r.action is not None) + (r.band is not None)
                if spec > best_specificity:
                    best, best_specificity = r, spec
        return best or self.fallback


# The planner names work by what it is (bug-fixing, testing); the policy names it
# by who does it. This one table joins the two vocabularies.
PLANNER_DOMAINS = {
    "bug-fixing": "code", "feature-implementation": "code", "refactoring": "code",
    "performance-optimization": "code", "dependency-migration": "code",
    "testing": "tests", "documentation": "docs",
}


def policy_domain(planner_domain: str) -> str:
    return PLANNER_DOMAINS.get(planner_domain, planner_domain)


def default_policy() -> Policy:
    """A small, honest starting table mapping the leerie domains to the bench.

    Cheap tier for read/verify-heavy roles, frontier only where the band earns
    it. This is a seed, meant to be edited and versioned, not a finished model.
    """
    cheap = "claude-haiku-4-5"
    mid = "claude-sonnet-5"
    frontier = "claude-opus-4-8"

    rules = (
        Rule("r-spec", "spec", (CandidateSpec("requirements-analyst", mid, "medium", 40_000, "mid"),)),
        Rule("r-design", "design", (
            CandidateSpec("principal-architect", frontier, "high", 80_000, "frontier"),
            CandidateSpec("principal-architect", mid, "high", 60_000, "mid"),
        ), band="large"),
        Rule("r-design-small", "design", (
            CandidateSpec("principal-architect", mid, "medium", 50_000, "mid"),
        )),
        Rule("r-code", "code", (
            CandidateSpec("implementer", mid, "medium", 60_000, "mid"),
        )),
        Rule("r-code-large", "code", (
            CandidateSpec("implementer", frontier, "high", 100_000, "frontier"),
            CandidateSpec("implementer", mid, "high", 80_000, "mid"),
        ), band="large"),
        Rule("r-tests", "tests", (CandidateSpec("test-engineer", mid, "medium", 50_000, "mid"),)),
        Rule("r-deps", "deps", (CandidateSpec("dependency-manager", cheap, "low", 20_000, "cheap"),)),
        Rule("r-review", "review", (
            CandidateSpec("code-reviewer", mid, "medium", 40_000, "mid"),
            CandidateSpec("adversarial-critic", mid, "high", 40_000, "mid"),
        )),
        Rule("r-security", "security", (
            CandidateSpec("security-reviewer", frontier, "high", 60_000, "frontier"),
            CandidateSpec("security-reviewer", mid, "high", 50_000, "mid"),
        )),
        Rule("r-docs", "docs", (CandidateSpec("docs-engineer", cheap, "low", 30_000, "cheap"),)),
        Rule("r-prose", "prose", (CandidateSpec("journal-stylist", cheap, "low", 20_000, "cheap"),)),
    )
    fallback = Rule("r-fallback", "*", (CandidateSpec("implementer", mid, "medium", 60_000, "mid"),))
    return Policy("policy-2026.09.1", rules, fallback)
