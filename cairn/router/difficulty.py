"""Difficulty from deterministic signals — never a self-reported number.

We band a task by what we can count: files it touches, lines it changes, and
how many other subtasks depend on it (fan-out / blast radius). The band feeds
the routing policy. It is a sizing signal, not a promise about turn count —
size does not predict effort well, so the band only picks a tier, and the
verification gate, not the band, decides correctness.
"""

from __future__ import annotations

from dataclasses import dataclass

from ..types import SCALE

BANDS = ("trivial", "small", "moderate", "large")


@dataclass(frozen=True)
class Signals:
    files: int = 1
    lines: int = 0
    fan_out: int = 0  # dependents in the graph (blast radius)


def score(sig: Signals) -> int:
    """A 0..SCALE difficulty score from countable signals."""
    # Saturating, integer, monotonic in each signal. Weights are deliberate and
    # documented rather than tuned, so the score is auditable.
    raw = 40 * sig.files + 1 * sig.lines + 60 * sig.fan_out
    return min(SCALE, raw)


def band(sig: Signals) -> str:
    s = score(sig)
    if s < 120:
        return "trivial"
    if s < 350:
        return "small"
    if s < 700:
        return "moderate"
    return "large"
