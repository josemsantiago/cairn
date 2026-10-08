"""Wiring. `default_stack()` assembles the pieces into a ready orchestrator.

Kept separate from the modules so the parts stay independently testable and the
wiring is the only place that knows about all of them.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from .ledger import Ledger, ProvenanceGraph
from .memory import Memory
from .observe import Tracer
from .router import Router, default_policy
from .security import AutonomyPolicy, load_bench
from .types import CapabilityManifest

_CAPS_YAML = Path(__file__).parent / "data" / "capabilities.yaml"


@dataclass
class Stack:
    ledger: Ledger
    provenance: ProvenanceGraph
    router: Router
    autonomy: AutonomyPolicy
    capabilities: dict[str, CapabilityManifest]
    tracer: Tracer
    memory: Memory
    verify_key: Any = None  # Ed25519 public key; pass to ledger.verify_chain()


def default_stack(
    db_path: str = ":memory:",
    agents_dir: str = "~/.claude/agents",
    sign: bool = True,
    signing_key: Ed25519PrivateKey | None = None,
) -> Stack:
    # Sign by default. A bare hash chain catches naive edits and deletions but
    # not a full recompute by someone with DB write access; the signature closes
    # that, provided the verifier holds the public key and the head is anchored
    # somewhere the writer can't reach.
    # Pass a persistent key when several processes write one ledger.
    if signing_key is None and sign:
        signing_key = Ed25519PrivateKey.generate()
    ledger = Ledger(db_path, signing_key=signing_key)
    prov = ProvenanceGraph(db_path)
    tracer = Tracer()
    memory = Memory(db_path)
    # Past outcomes bias routing: reliability flows from memory into the bench.
    # Snapshot semantics — the bench is enriched once here; episodes recorded
    # during this process affect the next Stack, not this one. Rebuild the Stack
    # (or re-apply) to pick up in-run learning.
    caps = memory.apply_reliability(load_bench(agents_dir, overrides=str(_CAPS_YAML)))
    router = Router(default_policy(), caps, ledger=ledger, provenance=prov, tracer=tracer)
    return Stack(ledger=ledger, provenance=prov, router=router,
                 autonomy=AutonomyPolicy(), capabilities=caps, tracer=tracer,
                 memory=memory, verify_key=signing_key.public_key() if signing_key else None)
