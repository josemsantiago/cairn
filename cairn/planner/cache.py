"""Content-addressed plan cache: same task + same repo state -> the same plan.

Honest scope: the key is an exact hash of (normalized task, repo-state hash), so
this hits on a re-run of the identical task, not on a paraphrase. Semantic task
normalization is unsolved, and an LLM normalizer would reintroduce the
nondeterminism the cache exists to remove — so we do not pretend to it. The value
is killing re-litigation of an unchanged task, not deduping natural language.
"""

from __future__ import annotations

import json
import sqlite3
from typing import Optional

from ..canon import content_hash
from .model import Plan

_SCHEMA = """
CREATE TABLE IF NOT EXISTS plans (
    key       TEXT PRIMARY KEY,
    plan_json TEXT NOT NULL
);
"""


def plan_key(task: str, repo_state_hash: str) -> str:
    return content_hash({"task": " ".join(task.lower().split()),
                         "repo": repo_state_hash})


class PlanCache:
    def __init__(self, path: str = ":memory:") -> None:
        self._db = sqlite3.connect(path)
        self._db.row_factory = sqlite3.Row
        self._db.executescript(_SCHEMA)
        self._db.commit()

    def get(self, key: str) -> Optional[Plan]:
        row = self._db.execute("SELECT plan_json FROM plans WHERE key=?", (key,)).fetchone()
        return Plan.from_json(json.loads(row["plan_json"])) if row else None

    def put(self, key: str, plan: Plan) -> None:
        self._db.execute("INSERT OR REPLACE INTO plans VALUES (?,?)",
                         (key, json.dumps(plan.to_json(), sort_keys=True)))
        self._db.commit()

    def close(self) -> None:
        self._db.close()
