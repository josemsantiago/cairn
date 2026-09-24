"""Persistent memory: what happened, so routing improves over time.

Each episode records how one routed piece of work turned out (agent, domain,
verdict, success). The router reads back per-agent reliability and lets it raise
an agent's score — a past record of passing is evidence, re-derived nowhere.

The hard problem in agent memory is not remembering, it is forgetting: stale
memory is the dominant production failure mode. So episodes carry a logical
timestamp, `expire(before)` marks old ones stale, and reliability excludes stale
episodes by default. Memory ages out; it does not accrete forever.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from typing import Optional

from ..types import CapabilityManifest

_SCHEMA = """
CREATE TABLE IF NOT EXISTS episodes (
    id      INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id  TEXT NOT NULL,
    domain  TEXT NOT NULL,
    agent   TEXT NOT NULL,
    verdict TEXT NOT NULL,
    success INTEGER NOT NULL,
    ts      INTEGER NOT NULL,
    task    TEXT NOT NULL DEFAULT '',
    stale   INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS ix_ep_agent ON episodes(agent);
CREATE INDEX IF NOT EXISTS ix_ep_domain ON episodes(domain);
"""


@dataclass(frozen=True)
class Episode:
    run_id: str
    domain: str
    agent: str
    verdict: str
    success: bool
    ts: int
    task: str = ""


class Memory:
    def __init__(self, path: str = ":memory:") -> None:
        self._db = sqlite3.connect(path)
        self._db.row_factory = sqlite3.Row
        self._db.executescript(_SCHEMA)
        self._db.commit()

    def record(self, ep: Episode) -> None:
        self._db.execute(
            "INSERT INTO episodes (run_id, domain, agent, verdict, success, ts, task) "
            "VALUES (?,?,?,?,?,?,?)",
            (ep.run_id, ep.domain, ep.agent, ep.verdict, int(ep.success), ep.ts, ep.task),
        )
        self._db.commit()

    def agent_reliability(self, agent: str, include_stale: bool = False) -> dict:
        clause = "" if include_stale else " AND stale=0"
        row = self._db.execute(
            f"SELECT COUNT(*) AS runs, COALESCE(SUM(success),0) AS passes "
            f"FROM episodes WHERE agent=?{clause}", (agent,)
        ).fetchone()
        return {"runs": row["runs"], "passes": row["passes"]}

    def recall(self, domain: str, limit: int = 10, include_stale: bool = False) -> list[Episode]:
        clause = "" if include_stale else " AND stale=0"
        rows = self._db.execute(
            f"SELECT * FROM episodes WHERE domain=?{clause} ORDER BY ts DESC LIMIT ?",
            (domain, limit),
        ).fetchall()
        return [Episode(r["run_id"], r["domain"], r["agent"], r["verdict"],
                        bool(r["success"]), r["ts"], r["task"]) for r in rows]

    def expire(self, before_ts: int) -> int:
        """Mark episodes older than `before_ts` stale. Returns how many."""
        cur = self._db.execute("UPDATE episodes SET stale=1 WHERE ts<? AND stale=0",
                               (before_ts,))
        self._db.commit()
        return cur.rowcount

    def apply_reliability(
        self, bench: dict[str, CapabilityManifest]
    ) -> dict[str, CapabilityManifest]:
        """Return the bench with each agent's reliability filled from memory.

        The router already weights reliability, so feeding it here is the whole
        learning loop: agents that have passed get routed more.
        """
        out: dict[str, CapabilityManifest] = {}
        for name, manifest in bench.items():
            rel = self.agent_reliability(name)
            out[name] = manifest.model_copy(update={"reliability": rel})
        return out

    def close(self) -> None:
        self._db.close()
