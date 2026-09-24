"""The provenance graph: events, evidence, decisions, and outcomes, typed.

The ledger records *what* was decided. The provenance graph records *what it
rested on* — which event triggered it, which evidence supports it, what it later
produced. Explanations are rendered from this graph, never from a model's
after-the-fact narration (see explain.engine).

Backed by the same SQLite file as the ledger so a decision_id joins both.
"""

from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass

from ..types import ProvEdgeKind, ProvNodeKind

_SCHEMA = """
CREATE TABLE IF NOT EXISTS prov_nodes (
    node_id  TEXT PRIMARY KEY,
    kind     TEXT NOT NULL,
    run_id   TEXT,
    label    TEXT,
    attrs    TEXT NOT NULL DEFAULT '{}'
);
CREATE TABLE IF NOT EXISTS prov_edges (
    src   TEXT NOT NULL,
    dst   TEXT NOT NULL,
    kind  TEXT NOT NULL,
    UNIQUE(src, dst, kind)
);
CREATE INDEX IF NOT EXISTS ix_prov_run ON prov_nodes(run_id);
CREATE INDEX IF NOT EXISTS ix_prov_dst ON prov_edges(dst);
CREATE INDEX IF NOT EXISTS ix_prov_src ON prov_edges(src);
"""


@dataclass(frozen=True)
class ProvNode:
    node_id: str
    kind: ProvNodeKind
    run_id: str | None
    label: str
    attrs: dict


class ProvenanceGraph:
    def __init__(self, path: str = ":memory:") -> None:
        self._db = sqlite3.connect(path)
        self._db.row_factory = sqlite3.Row
        self._db.executescript(_SCHEMA)
        self._db.commit()

    def close(self) -> None:
        self._db.close()

    def add_node(
        self, node_id: str, kind: ProvNodeKind, *, run_id: str | None = None,
        label: str = "", attrs: dict | None = None,
    ) -> str:
        self._db.execute(
            "INSERT OR REPLACE INTO prov_nodes VALUES (?,?,?,?,?)",
            (node_id, kind.value, run_id, label, json.dumps(attrs or {}, sort_keys=True)),
        )
        self._db.commit()
        return node_id

    def add_edge(self, src: str, dst: str, kind: ProvEdgeKind) -> None:
        self._db.execute(
            "INSERT OR IGNORE INTO prov_edges VALUES (?,?,?)", (src, dst, kind.value)
        )
        self._db.commit()

    def node(self, node_id: str) -> ProvNode | None:
        r = self._db.execute(
            "SELECT * FROM prov_nodes WHERE node_id=?", (node_id,)
        ).fetchone()
        if r is None:
            return None
        return ProvNode(r["node_id"], ProvNodeKind(r["kind"]), r["run_id"],
                        r["label"], json.loads(r["attrs"]))

    def supporting(self, decision_id: str) -> list[ProvNode]:
        """Evidence and events this decision rests on, deterministically ordered.

        Follows incoming supports / corroborates / derived_from / causal_dependence
        / triggered_by edges — the relations that answer "what backed this".
        """
        kinds = (
            ProvEdgeKind.SUPPORTS.value, ProvEdgeKind.CORROBORATES.value,
            ProvEdgeKind.DERIVED_FROM.value, ProvEdgeKind.CAUSAL_DEPENDENCE.value,
            ProvEdgeKind.TRIGGERED_BY.value,
        )
        placeholders = ",".join("?" * len(kinds))
        rows = self._db.execute(
            f"SELECT src FROM prov_edges WHERE dst=? AND kind IN ({placeholders}) "
            "ORDER BY src",
            (decision_id, *kinds),
        ).fetchall()
        out = []
        for r in rows:
            n = self.node(r["src"])
            if n is not None:
                out.append(n)
        return out

    def contradicting(self, decision_id: str) -> list[ProvNode]:
        rows = self._db.execute(
            "SELECT src FROM prov_edges WHERE dst=? AND kind IN (?,?) ORDER BY src",
            (decision_id, ProvEdgeKind.CONTRADICTS.value, ProvEdgeKind.INVALIDATES.value),
        ).fetchall()
        return [n for r in rows if (n := self.node(r["src"])) is not None]

    def outcomes(self, decision_id: str) -> list[ProvNode]:
        rows = self._db.execute(
            "SELECT dst FROM prov_edges WHERE src=? AND kind=? ORDER BY dst",
            (decision_id, ProvEdgeKind.CAUSAL_DEPENDENCE.value),
        ).fetchall()
        return [n for r in rows if (n := self.node(r["dst"])) is not None]
