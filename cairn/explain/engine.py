"""Explanations rendered from the decision record — deterministically.

Scope, stated plainly: these explanations are faithful to the *policy layer* —
the deterministic function that scored the candidates and picked a winner. They
are not a claim about a language model's internal reasoning. There is no LLM
narration step here; a template turns the recorded numbers into prose, so the
explanation always cites the exact scores that drove the decision.

"Decisive factors" are computed by ablation: a sub-score is decisive if zeroing
it, for every candidate, would change the winner. That is a counterfactual the
reader can check, and the faithfulness auditor checks it independently.
"""

from __future__ import annotations

from ..ledger.provenance import ProvenanceGraph
from ..router.router import LOW_MARGIN
from ..types import Candidate, DecisionRecord, DecisionType

_DIMS = ("skill_match", "cost_penalty", "autonomy_fit", "reliability")
_DISQUALIFIED_PREFIX = "missing permission"


def _score_for(c: Candidate, drop: str | None = None) -> int:
    """The candidate's effective score, honoring the router's disqualification.

    A permission-disqualified candidate is pinned to 0 by the router regardless
    of its sub-scores; the ablation must respect that, or it reconstructs a
    disqualified option as the winner and reports factors that never decided
    anything.
    """
    if c.rejected_reason and c.rejected_reason.startswith(_DISQUALIFIED_PREFIX):
        return 0
    return _net(c.sub_scores, drop)


def _net(sub: dict[str, int], drop: str | None = None) -> int:
    # net = skill_match - cost_penalty + autonomy_fit + reliability
    # (cost_penalty stored positive; autonomy_fit stored as a non-positive term)
    contrib = {
        "skill_match": sub.get("skill_match", 0),
        "cost_penalty": -sub.get("cost_penalty", 0),
        "autonomy_fit": sub.get("autonomy_fit", 0),
        "reliability": sub.get("reliability", 0),
    }
    if drop is not None:
        contrib[drop] = 0
    return max(0, min(1000, sum(contrib.values())))


def _winner(cands: list[Candidate], drop: str | None = None) -> str:
    ranked = sorted(cands, key=lambda c: (-_score_for(c, drop), c.option))
    return ranked[0].option


def _lead(cands: list[Candidate], winner: str, drop: str) -> int:
    """Winner's lead over the best rival with one sub-score removed, unclamped.

    Unclamped on purpose: clamping both totals to 0 manufactures a tie that the
    name-order tiebreak then "flips", which would call a factor decisive when
    every candidate scored the same on it.
    """
    def raw(c: Candidate) -> int | None:
        if c.rejected_reason and c.rejected_reason.startswith(_DISQUALIFIED_PREFIX):
            return None
        sub = dict(c.sub_scores)
        sub[drop] = 0
        return sub.get("skill_match", 0) - sub.get("cost_penalty", 0) \
            + sub.get("autonomy_fit", 0) + sub.get("reliability", 0)
    scores = {c.option: raw(c) for c in cands}
    rivals = [v for k, v in scores.items() if k != winner and v is not None]
    return (scores[winner] or 0) - max(rivals) if rivals else 1


def decisive_factors(record: DecisionRecord) -> list[str]:
    """Sub-scores whose removal erases the winner's lead. Sorted, deterministic."""
    cands = record.candidates
    if len(cands) < 2 or record.chosen is None:
        return []
    return [d for d in _DIMS if _lead(cands, record.chosen.option, d) <= 0]


def _explain_unscored(record: DecisionRecord) -> str:
    """Gate, plan, and delivery records: say what each check found, not a ranking."""
    ids = record.outcome.external_ids
    where = (" for the whole task" if record.subtask_id == "acceptance"
             else f" for subtask {record.subtask_id}" if record.subtask_id else "")
    lines = [f"{record.verdict_token}{where}."]
    if record.decision_type is DecisionType.GATE:
        lines.append("Rule: one reject stops the work; a pass needs two passes from two "
                     "different kinds of checker.")
        for c in record.candidates:
            verdict = {1000: "pass", 500: "escalate", 0: "reject"}.get(c.score, str(c.score))
            reason = ids.get(f"reason:{c.option}", c.rejected_reason or "")
            lines.append(f"  {c.option} ({ids.get(f'family:{c.option}', '?')}): {verdict}. {reason}".rstrip())
        items = sorted((int(k[5:]), v) for k, v in ids.items() if k.startswith("item:"))
        if items:
            lines.append("Checklist:")
            for i, v in items:
                status, where, text = (v.split(" | ", 2) + ["", ""])[:3]
                lines.append(f"  [{i}] {text}: {status}" + (f" ({where})" if where else ""))
        if ids.get("attempt", "1") != "1":
            lines.append("This is the rework after the first attempt was rejected.")
        if ids.get("agent"):
            lines.append(f"Work by {ids['agent']} on {ids.get('model_used', '?')}, session "
                         f"{ids.get('session_id') or '?'}, cost ${float(ids.get('cost_usd', '0')):.2f}.")
    else:
        if record.candidates:
            lines.append("Covers: " + ", ".join(c.option for c in record.candidates) + ".")
        for chk in (record.policy.checks if record.policy else []):
            lines.append(f"  {chk.name}: {chk.outcome}. {chk.detail}".rstrip())
        extra = {k: v for k, v in ids.items() if not k.startswith(("family:", "reason:", "item:"))}
        if extra:
            lines.append("Recorded: " + ", ".join(f"{k}={v}" for k, v in sorted(extra.items())) + ".")
    return "\n".join(lines)


def explain(record: DecisionRecord, provenance: ProvenanceGraph | None = None) -> str:
    if record.chosen is None or record.decision_type is DecisionType.GATE:
        return _explain_unscored(record)
    chosen = next((c for c in record.candidates if c.option == record.chosen.option), None)
    lines: list[str] = []
    model = record.model.id if record.model else "?"
    effort = record.model.effort if record.model and record.model.effort else "default"
    lines.append(f"{record.verdict_token}: {record.chosen.option} ({model}, effort {effort}).")
    if record.policy:
        n = len(record.candidates)
        lines.append(f"Rule {record.policy.rule_id}@{record.policy.rule_version}, "
                     f"{n} candidate{'s' if n != 1 else ''} weighed.")
    if chosen:
        parts = ", ".join(f"{k} {v}" for k, v in sorted(chosen.sub_scores.items()))
        lines.append(f"Score {chosen.score}/1000 ({parts}).")
    dec = decisive_factors(record)
    if dec:
        lines.append("Decisive: " + ", ".join(dec)
                     + (". Without it, the winner would lose its lead." if len(dec) == 1
                        else ". Without any one of these, the winner would lose its lead."))
    else:
        lines.append("No single factor is decisive. Removing any one sub-score "
                     "leaves the winner unchanged.")
    margin = record.chosen.decision_margin
    flag = "  [low margin, flagged for review]" if margin < LOW_MARGIN else ""
    if len(record.candidates) > 1:
        lines.append(f"Margin {margin} over the runner-up.{flag}")
    else:
        lines.append("The rule offers no other candidate, so there is no runner-up.")
    losers = [c for c in record.candidates if c.option != record.chosen.option]
    if losers:
        c = losers[0]
        lines.append(f"Runner-up {c.option}: {c.rejected_reason or 'lower score'}.")
    if record.outcome.external_ids.get("review_required") == "true":
        lines.append("A human approves before any world-changing action "
                     "(untrusted content or an autonomous actor).")
    if provenance is not None:
        support = provenance.supporting(record.decision_id)
        if support:
            lines.append("Rests on: " + ", ".join(f"{n.kind.value}:{n.label or n.node_id}"
                                                   for n in support) + ".")
    return "\n".join(lines)


def explain_struct(record: DecisionRecord) -> dict:
    """Machine-readable explanation: the same facts the prose renders."""
    return {
        "verdict": record.verdict_token,
        "chosen": record.chosen.option if record.chosen else None,
        "margin": record.chosen.decision_margin if record.chosen else None,
        "decisive": decisive_factors(record),
        "rule": (record.policy.rule_id if record.policy else None),
        "rule_version": (record.policy.rule_version if record.policy else None),
        "candidates": [
            {"option": c.option, "score": c.score, "sub_scores": c.sub_scores,
             "rejected_reason": c.rejected_reason}
            for c in record.candidates
        ],
    }
