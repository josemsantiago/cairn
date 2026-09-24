"""The planner: task -> classified -> decomposed -> scheduled, cached and logged.

Classification and decomposition are LLM judgment in production and pluggable
here; the defaults are deterministic so the pipeline is testable offline.
Scheduling is pure Python over the capability-tag graph. A cache hit replays an
approved plan verbatim, which is what stops a re-run from re-deriving (and
re-litigating) a plan it already made — the leerie failure the research flagged.
"""

from __future__ import annotations

from typing import Callable, Optional

from ..graph import Graph, Node, topological_waves
from ..ledger import Ledger
from ..types import (
    Candidate, Chosen, DecisionRecord, DecisionType, EdgeKind, NodeKind,
    PolicyCheck, PolicyRef, RetentionTier,
)
from .cache import PlanCache, plan_key
from .model import Plan, Subtask

Categories = list[tuple[str, str]]  # (domain, action)

_KEYWORDS: list[tuple[tuple[str, ...], tuple[str, str]]] = [
    (("test", "regression", "coverage"), ("testing", "write")),
    (("bug", "fix", "broken", "crash", "error"), ("bug-fixing", "fix")),
    (("refactor", "restructure", "clean up"), ("refactoring", "restructure")),
    (("perf", "optimi", "faster", "latency", "slow"), ("performance-optimization", "optimize")),
    (("doc", "readme", "comment", "changelog"), ("documentation", "write")),
    (("migrat", "upgrade", "bump", "dependency"), ("dependency-migration", "migrate")),
    (("feature", "add", "implement", "build", "support"), ("feature-implementation", "write")),
]


def default_classifier(task: str) -> Categories:
    low = task.lower()
    found = [cat for kws, cat in _KEYWORDS if any(k in low for k in kws)]
    seen: dict[tuple[str, str], None] = {}
    for cat in found:
        seen.setdefault(cat, None)
    cats = sorted(seen)
    return cats or [("feature-implementation", "write")]


def default_decomposer(task: str, categories: Categories) -> list[Subtask]:
    producer_tags = tuple(f"{d}:artifact" for d, _ in categories
                          if d not in ("testing", "documentation"))
    subs: list[Subtask] = []
    for i, (domain, action) in enumerate(categories):
        requires = producer_tags if domain in ("testing", "documentation") else ()
        subs.append(Subtask(
            id=f"s{i}", domain=domain, action=action,
            summary=f"{action} in {domain}",
            provides=(f"{domain}:artifact",), requires=requires))
    return subs


class Planner:
    def __init__(
        self,
        *,
        ledger: Optional[Ledger] = None,
        cache: Optional[PlanCache] = None,
        classifier: Callable[[str], Categories] = default_classifier,
        decomposer: Callable[[str, Categories], list[Subtask]] = default_decomposer,
    ) -> None:
        self.ledger = ledger
        self.cache = cache
        self.classifier = classifier
        self.decomposer = decomposer
        self._seq = 0

    def plan(self, task: str, repo_state_hash: str = "", run_id: str = "plan") -> Plan:
        key = plan_key(task, repo_state_hash)

        if self.cache is not None:
            hit = self.cache.get(key)
            if hit is not None:
                self._record(run_id, "PLAN:cache_hit", [], key, len(hit.waves))
                return hit

        categories = self.classifier(task)
        self._record(run_id, "CLASSIFY:done",
                     [Candidate(option=f"{d}/{a}", score=1000) for d, a in categories],
                     key, 0, dtype=DecisionType.CLASSIFY)
        subtasks = self.decomposer(task, categories)
        graph, waves = self.build_schedule(subtasks)
        plan = Plan(task=task, subtasks=subtasks, waves=waves, plan_hash=key)

        if self.cache is not None:
            self.cache.put(key, plan)
        self._record(run_id, "PLAN:built",
                     [Candidate(option=s.id, score=1000) for s in subtasks],
                     key, len(waves))
        return plan

    def build_schedule(self, subtasks: list[Subtask]) -> tuple[Graph, list[list[str]]]:
        graph = Graph()
        for s in subtasks:
            graph.add_node(Node(s.id, NodeKind.SUBTASK,
                                {"domain": s.domain, "action": s.action}))
        provides: dict[str, list[str]] = {}
        for s in subtasks:
            for tag in s.provides:
                provides.setdefault(tag, []).append(s.id)
        for s in subtasks:
            for tag in s.requires:
                for producer in provides.get(tag, []):
                    if producer != s.id:
                        graph.add_edge(producer, s.id, EdgeKind.DEPENDS_ON)
        return graph, topological_waves(graph)

    def _record(self, run_id, verdict, candidates, key, wave_count,
                dtype=DecisionType.DECOMPOSE) -> None:
        if self.ledger is None:
            return
        self._seq += 1
        did = f"{run_id}:plan:{self._seq}"
        rec = DecisionRecord(
            decision_id=did, run_id=run_id, ts_monotonic=self._seq,
            decision_type=dtype, candidates=candidates,
            chosen=Chosen(option=candidates[0].option, decision_margin=0)
            if candidates else None,
            policy=PolicyRef(rule_id="planner", rule_version="1",
                             checks=[PolicyCheck(name="plan_key", outcome="pass", detail=key)]),
            verdict_token=verdict, rationale_ref=did, tier=RetentionTier.T1)
        rec.outcome.external_ids["waves"] = str(wave_count)
        self.ledger.append(rec)
