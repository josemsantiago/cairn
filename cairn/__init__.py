"""Cairn — a deterministic, explainability-first orchestrator for SWE agents.

The load-bearing idea: you cannot make the model deterministic, so make the
control plane deterministic and every decision replayable, and record why each
decision was made in one append-only, queryable ledger. The ledger is the
product.
"""

from __future__ import annotations

from .version import __version__

__all__ = ["__version__"]
