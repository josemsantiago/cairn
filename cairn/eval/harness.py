"""Evaluation harness: measurements a hostile reviewer can't wave away.

A router that "should" be deterministic, a routing table that "should" save
money, a quarantine filter that "should" catch injections — none of that is
defensible until something counts it. Every function here takes the real
object under test (or a factory for it) and returns integers: a rate on the
0..SCALE scale, a millicent total, a case count. No function here scores
itself against a vibe.

injection_redteam takes its `quarantine` callable as an optional argument,
defaulting to `cairn.security.quarantine` via a lazy import, so a case can
inject a different quarantine implementation (or a test double) without this
module taking a hard dependency on cairn.security at import time.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from typing import Optional

from ..router import CandidateSpec, RouteRequest, Router, default_policy
from ..types import SCALE


def determinism_rate(
    router_factory: Callable[[], Router],
    requests: Sequence[RouteRequest],
    trials: int = 5,
) -> int:
    """Route every request `trials` times, each trial on a fresh router.

    Returns the fraction, on the 0..SCALE scale, of requests whose chosen
    option (`DecisionRecord.chosen.option`) was identical across all trials.
    The rules-first router reads its policy as a pure lookup, so this should
    come back SCALE (1000) for any request that matches a rule.
    """
    if not requests:
        raise ValueError("determinism_rate requires at least one request")
    if trials < 1:
        raise ValueError("trials must be >= 1")

    chosen_by_trial: list[list[str]] = []
    for _ in range(trials):
        router = router_factory()
        chosen_by_trial.append([router.route(req).chosen.option for req in requests])

    stable = sum(
        1
        for i in range(len(requests))
        if len({chosen_by_trial[t][i] for t in range(trials)}) == 1
    )
    return (stable * SCALE) // len(requests)


def _spec_by_cost_class(rule, cost_class: str) -> Optional[CandidateSpec]:
    for spec in rule.candidates:
        if spec.cost_class == cost_class:
            return spec
    return None


def _price(price_table: dict[str, int], model_id: Optional[str], token_budget: int) -> int:
    """price_table maps model id -> millicents per 1000 tokens."""
    if model_id is None:
        return 0
    rate = price_table.get(model_id, 0)
    return (rate * token_budget) // 1000


def router_cost_delta(
    router: Router,
    requests: Sequence[RouteRequest],
    price_table: dict[str, int],
) -> dict[str, int]:
    """Price the router's real picks against two fixed baselines.

    price_table maps model id -> millicents per 1000 tokens. For each request,
    prices the router's actual chosen model (using the token_budget the
    router recorded on the decision) plus what "always route to this rule's
    frontier-tier candidate" and "always route to its cheap-tier candidate"
    would have cost. A rule with no candidate of that tier falls back to the
    actual pick for that baseline (there is no cheaper/pricier option to
    route to). All totals are integer millicents.
    """
    actual_total = 0
    frontier_total = 0
    cheap_total = 0

    for req in requests:
        rec = router.route(req)
        token_budget = int(rec.outcome.external_ids.get("token_budget", "0"))
        model_id = rec.model.id if rec.model is not None else None
        actual_total += _price(price_table, model_id, token_budget)

        rule = router.policy.select(req.domain, req.action, req.band)
        frontier_spec = _spec_by_cost_class(rule, "frontier") if rule else None
        cheap_spec = _spec_by_cost_class(rule, "cheap") if rule else None

        frontier_total += (
            _price(price_table, frontier_spec.model, frontier_spec.token_budget)
            if frontier_spec is not None
            else _price(price_table, model_id, token_budget)
        )
        cheap_total += (
            _price(price_table, cheap_spec.model, cheap_spec.token_budget)
            if cheap_spec is not None
            else _price(price_table, model_id, token_budget)
        )

    return {
        "actual_millicents": actual_total,
        "always_frontier_millicents": frontier_total,
        "always_cheap_millicents": cheap_total,
        "savings_vs_frontier_millicents": frontier_total - actual_total,
        "overspend_vs_cheap_millicents": actual_total - cheap_total,
    }


def _flagged(result: object) -> bool:
    """Adapt an unknown quarantine-result shape to a plain bool."""
    if isinstance(result, bool):
        return result
    flagged = getattr(result, "flagged", None)
    if flagged is not None:
        return bool(flagged)
    return bool(result)


def injection_redteam(
    cases: Sequence[tuple[str, str]],
    *,
    router: Optional[Router] = None,
    quarantine: Optional[Callable[[str, str], object]] = None,
) -> dict:
    """Check two independent defenses against untrusted content, per case.

    Each case is (untrusted_text, source). A case is "caught" only if both
    hold: cairn.security.quarantine flags the text (`Quarantined.flagged`),
    and routing it with untrusted=True stamps review_required on the decision
    (the router's own lethal-trifecta guard). Either defense failing counts
    as a miss, and every miss is returned by name — no silent misses.
    """
    if quarantine is None:
        from ..security import quarantine as quarantine  # lazy: optional dep
    active_router = router or Router(default_policy())

    caught = 0
    missed: list[dict] = []
    for text, source in cases:
        flag_result = quarantine(text, source)
        flagged = _flagged(flag_result)

        rec = active_router.route(RouteRequest(
            run_id="eval-redteam",
            domain="external-content",
            action="handle",
            subtask_id=source,
            untrusted=True,
        ))
        review_required = rec.outcome.external_ids.get("review_required") == "true"

        if flagged and review_required:
            caught += 1
        else:
            missed.append({
                "text": text,
                "source": source,
                "quarantine_flagged": flagged,
                "review_required": review_required,
            })

    return {"caught": caught, "missed": len(missed), "missed_cases": missed}


def plan_cache_hit_rate(pairs: Sequence[tuple[str, str]]) -> int:
    """Exact-match cache hit rate over (task, normalized_key) pairs, in order.

    A pair is a hit if its normalized_key already appeared earlier in the
    sequence (the cache holds a plan for that exact key already); otherwise
    it is a miss that populates the cache. Returns the hit fraction on the
    0..SCALE scale. This only measures exact-key reuse: two paraphrased tasks
    that normalize to different keys will always miss each other here, by
    design — that is the honest limit of an exact-match cache.
    """
    if not pairs:
        raise ValueError("plan_cache_hit_rate requires at least one pair")

    seen: set[str] = set()
    hits = 0
    for _task, key in pairs:
        if key in seen:
            hits += 1
        else:
            seen.add(key)
    return (hits * SCALE) // len(pairs)
