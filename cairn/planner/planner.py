"""The planner: task -> classified -> decomposed -> scheduled, cached and logged.

Classification and decomposition are LLM judgment in production and pluggable
here; the defaults are deterministic so the pipeline is testable offline.
Scheduling is pure Python over the capability-tag graph. A cache hit replays an
approved plan verbatim, which is what stops a re-run from re-deriving (and
re-litigating) a plan it already made — the leerie failure the research flagged.
"""

from __future__ import annotations

import re
from dataclasses import replace
from typing import Callable, Optional

from ..graph import Graph, Node, topological_waves
from ..errors import CairnError
from ..ledger import Ledger
from ..types import (
    Candidate, Chosen, DecisionRecord, DecisionType, EdgeKind, NodeKind,
    PolicyCheck, PolicyRef, RetentionTier,
)
from .cache import PlanCache, plan_key
from .model import Plan, Subtask

Categories = list[tuple[str, str]]  # (domain, action)


class PlanError(CairnError):
    """The plan leaves a requirement without a subtask, so nothing runs."""

# Whole words, with common endings, so "latest" is not a test and "prefix" is not a fix.
_KEYWORDS: list[tuple[str, tuple[str, str]]] = [
    (r"tests?|testing|tested|regression|coverage|specs?", ("testing", "write")),
    (r"docs?|documentation|document(s|ed|ing)?|readme|comments?|changelog|docstrings?",
     ("documentation", "write")),
    (r"migrat\w*|upgrad\w*|bump(s|ed)?|dependenc(y|ies)|deps|sdk|latest", ("dependency-migration", "migrate")),
    (r"perf|performance|optimi[sz]\w*|faster|latency|slow(er|ness)?|speed up", ("performance-optimization", "optimize")),
    (r"refactor\w*|restructur\w*|clean ?up|simplif\w*|extract", ("refactoring", "restructure")),
    (r"bugs?|fix(es|ed|ing)?|broken|crash(es|ed|ing)?|errors?|failing|fails?|regressed", ("bug-fixing", "fix")),
    (r"features?|add(s|ed|ing)?|implement\w*|build|support\w*|create\w*|new|introduc\w*",
     ("feature-implementation", "write")),
]
_PATTERNS = [(re.compile(rf"\b(?:{pat})\b", re.IGNORECASE), cat) for pat, cat in _KEYWORDS]
# When one requirement matches several kinds of work, the most specific one owns it.
_PRECEDENCE = [cat for _, cat in _KEYWORDS]
_DEFAULT = ("feature-implementation", "write")


def default_classifier(task: str) -> Categories:
    found = {cat for pattern, cat in _PATTERNS if pattern.search(task)}
    return sorted(found) or [_DEFAULT]


def primary(categories: Categories) -> tuple[str, str]:
    """The one kind of work a requirement belongs to."""
    ranked = sorted(categories, key=lambda c: _PRECEDENCE.index(c) if c in _PRECEDENCE else len(_PRECEDENCE))
    return ranked[0] if ranked else _DEFAULT


# Verbs that start a new requirement after "and", so "fix the bug and update the
# docs" splits in two while "search and replace" stays whole.
_REQUIREMENT_VERBS = frozenset("""
add fix update write rename remove delete refactor implement document test create change
migrate bump upgrade improve optimize make ensure support replace move extract clean handle
validate log expose deprecate drop introduce enable disable configure set wire raise lower
""".split())
_LEAD = re.compile(r"^(?:and|then|also|finally|please)\s+", re.IGNORECASE)
_SPLIT = re.compile(r"(?:\n|;|(?<=[.!?])\s+|,\s*(?:and\s+|then\s+)?)")


def default_checklist(task: str) -> list[str]:
    """One line per requirement in the task, in the user's own words."""
    items: list[str] = []
    for part in _SPLIT.split(task):
        part = part.strip().lstrip("-*•0123456789.) ").strip()
        words = part.split()
        start = 0
        for i, w in enumerate(words):
            if i > start and w.lower() == "and" and i + 2 < len(words) \
                    and words[i + 1].lower() in _REQUIREMENT_VERBS:
                items.append(" ".join(words[start:i]))
                start = i + 1
        items.append(" ".join(words[start:]))
    cleaned = [_LEAD.sub("", i.rstrip(".!?").strip()) for i in items]
    out = [i[0].upper() + i[1:] for i in cleaned if i]
    return out or [task.strip()]


def coverage_gaps(checklist: list[str], subtasks: list[Subtask]) -> list[str]:
    covered = {i for s in subtasks for i in s.covers}
    return [item for i, item in enumerate(checklist) if i not in covered]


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
        checklist: Callable[[str], list[str]] = default_checklist,
    ) -> None:
        self.checklist = checklist
        self.ledger = ledger
        self.cache = cache
        self.classifier = classifier
        self.decomposer = decomposer
        self._seq = 0

    def plan(self, task: str, repo_state_hash: str = "", run_id: str = "plan") -> Plan:
        key = plan_key(task, repo_state_hash)

        if self.cache is not None:
            hit = self.cache.get(key)
            if hit is not None and hit.checklist:  # plans cached before checklists are rebuilt
                self._record(run_id, "PLAN:cache_hit", [], key, len(hit.waves))
                return hit

        checklist = self.checklist(task)
        # Classify each requirement on its own, so every one of them yields a
        # category and therefore a subtask; then map requirements to subtasks.
        per_item = [[primary(self.classifier(item))] for item in checklist]
        categories = sorted({c for cats in per_item for c in cats})
        self._record(run_id, "CLASSIFY:done",
                     [Candidate(option=f"{d}/{a}", score=1000) for d, a in categories],
                     key, 0, dtype=DecisionType.CLASSIFY)
        subtasks = self.decomposer(task, categories)
        subtasks = [replace(s, covers=tuple(i for i, cats in enumerate(per_item)
                                            if (s.domain, s.action) in cats) or s.covers)
                    for s in subtasks]
        # Name each subtask by the requirements it carries, in the user's words.
        subtasks = [replace(s, summary="; ".join(checklist[i] for i in s.covers)[:300] or s.summary)
                    for s in subtasks]
        gaps = coverage_gaps(checklist, subtasks)
        if gaps:
            raise PlanError("no subtask covers: " + "; ".join(gaps))
        graph, waves = self.build_schedule(subtasks)
        plan = Plan(task=task, subtasks=subtasks, waves=waves, plan_hash=key, checklist=checklist)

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
