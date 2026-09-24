"""Canonical serialization and content hashing.

The ledger's tamper-evidence rests on one rule: the same logical object always
serializes to the same bytes. We get that from sorted keys, tight separators,
and a refusal to hash floats (their text form is platform-dependent). Callers
that need a number in a hashed record store it as an int or a string.
"""

from __future__ import annotations

import hashlib
import json
from typing import Any


class NonCanonical(ValueError):
    """Raised when a value cannot be serialized deterministically."""


def _check(value: Any, path: str = "$") -> None:
    if isinstance(value, float):
        raise NonCanonical(
            f"float at {path}: store as int or str, floats hash inconsistently"
        )
    if isinstance(value, dict):
        for k, v in value.items():
            if not isinstance(k, str):
                raise NonCanonical(f"non-string key at {path}: {k!r}")
            _check(v, f"{path}.{k}")
    elif isinstance(value, (list, tuple)):
        for i, v in enumerate(value):
            _check(v, f"{path}[{i}]")


def canonical_bytes(value: Any) -> bytes:
    """Serialize to the one byte string that represents this value."""
    _check(value)
    return json.dumps(
        value,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    ).encode("utf-8")


def content_hash(value: Any) -> str:
    """SHA-256 of the canonical bytes, hex, prefixed so the algorithm is visible."""
    return "sha256:" + hashlib.sha256(canonical_bytes(value)).hexdigest()


def chain_hash(prev_hash: str | None, entry: dict[str, Any]) -> str:
    """Hash an entry against its predecessor to form an append-only chain."""
    return content_hash({"prev": prev_hash, "entry": entry})
