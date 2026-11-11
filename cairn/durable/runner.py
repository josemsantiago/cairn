"""Journaled step execution: replay-of-a-recording, not new-run determinism.

A DurableRunner records each step's result under an idempotency key. The
first call to `step` runs fn and commits its result to the journal; every
later call with the same key returns the recorded result and never runs fn
again. That is the weaker of the two guarantees the research names: it
replays a taped run, it does not make an arbitrary program deterministic.
Callers still owe each step a side-effect-free retry story if fn itself is
not idempotent.

The surface here (`step`, `journal_path`, a SQLite file) is a thin, swappable
port. A Temporal-backed runner can implement the same `step` signature later
without callers changing.
"""

from __future__ import annotations

import json
import sqlite3
from typing import Any, Callable

from ..canon import canonical_bytes, content_hash
from ..errors import CairnError


class DurableError(CairnError):
    """A durable step could not be recorded or replayed."""


_SCHEMA = """
CREATE TABLE IF NOT EXISTS steps (
    seq         INTEGER PRIMARY KEY AUTOINCREMENT,
    key         TEXT UNIQUE NOT NULL,
    result_json TEXT NOT NULL
);
"""


class DurableRunner:
    """A journaled step runner over SQLite.

    Construct a new instance on the same `journal_path` after a crash: steps
    already recorded replay from the journal; only new steps call fn.
    """

    def __init__(self, journal_path: str = ":memory:", guard: bool = False) -> None:
        """With guard, a row is trusted only if it existed when this runner opened
        the journal or this runner wrote it. A row that appears mid-run from
        anywhere else, such as code under test forging a verdict, stops the run."""
        self.journal_path = journal_path
        self._db = sqlite3.connect(journal_path)
        self._db.row_factory = sqlite3.Row
        self._db.executescript(_SCHEMA)
        self._db.commit()
        self._guard = guard
        self._trusted = self.completed_keys() if guard else set()

    def close(self) -> None:
        self._db.close()

    def get(self, key: str) -> Any:
        """The recorded result for `key`, or None if that step has not run."""
        recorded = self._lookup(key)
        return None if recorded is None else json.loads(recorded)

    def step(self, key: str, fn: Callable[..., Any], *args: Any, **kwargs: Any) -> Any:
        """Run fn under `key`, or replay its recorded result.

        `key` must be unique per logical step and stable across a crash and
        restart (see `idempotency_key`). fn's result must be JSON-serializable;
        it is stored as canonical JSON, and both the first call and any replay
        return the JSON round-trip of that result, not the original object.
        """
        recorded = self._lookup(key)
        if recorded is not None:
            return json.loads(recorded)

        result = fn(*args, **kwargs)
        body = canonical_bytes(result).decode("utf-8")
        try:
            self._db.execute(
                "INSERT INTO steps (key, result_json) VALUES (?, ?)", (key, body)
            )
            self._db.commit()
            self._trusted.add(key)
        except sqlite3.IntegrityError:
            # Another runner on the same journal recorded this key first;
            # its result is now the record of truth, not fn's fresh one.
            self._db.rollback()
            recorded = self._lookup(key)
            if recorded is None:  # pragma: no cover - defensive, not reachable
                raise DurableError(f"step {key!r} could not be recorded")
            return json.loads(recorded)
        return json.loads(body)

    def _lookup(self, key: str) -> str | None:
        row = self._db.execute(
            "SELECT result_json FROM steps WHERE key=?", (key,)
        ).fetchone()
        if row is None:
            return None
        if self._guard and key not in self._trusted:
            raise DurableError(f"journal row {key[:12]} was not written by this run; stopping")
        return row["result_json"]

    def completed_keys(self) -> set[str]:
        """Keys already recorded in the journal."""
        rows = self._db.execute("SELECT key FROM steps").fetchall()
        return {row["key"] for row in rows}

    def reset(self) -> None:
        """Clear the journal. Every step will run again."""
        self._db.execute("DELETE FROM steps")
        self._db.commit()


def idempotency_key(*parts: Any) -> str:
    """A stable hash of `parts`, suitable as a `step` key.

    Parts are stringified before hashing, so `1` and `"1"` collide by design
    — this is a naming scheme for logical steps, not a type-preserving codec.
    """
    return content_hash([str(p) for p in parts])
