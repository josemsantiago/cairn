"""The decision ledger: append-only, hash-chained, queryable, erasable.

Every routing, gating, and trigger decision lands here as one DecisionRecord.
Three properties matter and they usually fight each other; this store keeps all
three:

- Tamper-evident. Records form a SHA-256 chain (optionally Ed25519-signed).
  Altering or dropping a record breaks verify_chain().
- Queryable. "Why was subtask X gated this way?" is a WHERE clause, joined by
  the keys leerie's flat logs lacked (run_id, subtask_id, node_id, trace_id).
- Erasable. Sensitive payloads are encrypted under a per-record key. The chain
  covers a *commitment* to the payload, not the ciphertext, so deleting the key
  (shred) makes the content unrecoverable while the chain still verifies. That
  reconciles an immutable audit trail with a right-to-erasure request.
"""

from __future__ import annotations

import hashlib
import hmac
import sqlite3
from typing import Any, Optional

from cryptography.fernet import Fernet, InvalidToken

from ..canon import canonical_bytes, chain_hash
from ..errors import LedgerError, TamperError
from ..types import DecisionRecord

try:  # signing is optional; the chain stands without it
    from cryptography.hazmat.primitives.asymmetric.ed25519 import (
        Ed25519PrivateKey,
        Ed25519PublicKey,
    )
except Exception:  # pragma: no cover
    Ed25519PrivateKey = Ed25519PublicKey = None  # type: ignore


_SCHEMA = """
CREATE TABLE IF NOT EXISTS decisions (
    seq            INTEGER PRIMARY KEY AUTOINCREMENT,
    decision_id    TEXT UNIQUE NOT NULL,
    run_id         TEXT NOT NULL,
    subtask_id     TEXT,
    node_id        TEXT,
    trace_id       TEXT,
    parent_id      TEXT,
    decision_type  TEXT NOT NULL,
    verdict_token  TEXT NOT NULL,
    ts_monotonic   INTEGER NOT NULL,
    tier           INTEGER NOT NULL,
    body_json      TEXT NOT NULL,
    sensitive_hash TEXT,
    prev_hash      TEXT,
    entry_hash     TEXT NOT NULL,
    signature      TEXT,
    shredded       INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS ix_run ON decisions(run_id);
CREATE INDEX IF NOT EXISTS ix_subtask ON decisions(subtask_id);
CREATE INDEX IF NOT EXISTS ix_node ON decisions(node_id);
CREATE INDEX IF NOT EXISTS ix_trace ON decisions(trace_id);
CREATE INDEX IF NOT EXISTS ix_parent ON decisions(parent_id);
CREATE TABLE IF NOT EXISTS keyring (
    decision_id TEXT PRIMARY KEY,
    data_key    BLOB NOT NULL
);
CREATE TABLE IF NOT EXISTS blobs (
    decision_id TEXT PRIMARY KEY,
    ciphertext  BLOB NOT NULL
);
"""


class Ledger:
    def __init__(
        self,
        path: str = ":memory:",
        signing_key: "Ed25519PrivateKey | None" = None,
    ) -> None:
        # isolation_level=None: no implicit transactions, so append() can hold one
        # explicit BEGIN IMMEDIATE around read-prev-hash and insert. Two processes
        # writing one ledger then take turns instead of forking the chain.
        self._db = sqlite3.connect(path, timeout=30, isolation_level=None)
        self._db.row_factory = sqlite3.Row
        self._db.executescript(_SCHEMA)
        self._signing_key = signing_key

    def close(self) -> None:
        self._db.close()

    # --- append ------------------------------------------------------------

    def append(
        self, record: DecisionRecord, sensitive: Optional[dict[str, Any]] = None
    ) -> DecisionRecord:
        """Append a decision. Fills prev_hash/entry_hash/signature.

        `sensitive` is optional PII-bearing detail (raw prompt, response, ticket
        body). It is stored encrypted and can be shredded later; the record
        proper stays low-PII by design (summaries + hashes, not raw values).
        """
        self._db.execute("BEGIN IMMEDIATE")
        try:
            return self._append_locked(record, sensitive)
        except BaseException:
            if self._db.in_transaction:
                self._db.rollback()
            raise

    def _append_locked(
        self, record: DecisionRecord, sensitive: Optional[dict[str, Any]]
    ) -> DecisionRecord:
        row = self._db.execute(
            "SELECT entry_hash FROM decisions ORDER BY seq DESC LIMIT 1"
        ).fetchone()
        prev_hash = row["entry_hash"] if row else None

        body = record.hashable_body()
        body_json = canonical_bytes(body).decode()

        # Idempotent re-append: replaying a deterministic step re-emits the same
        # record. Identical body under the same id is a no-op (supports crash
        # restart); a different body is a real conflict and fails loud. A new
        # sensitive payload on an already-recorded body is ignored — the first
        # payload stands, which is the correct replay semantics.
        existing = self._db.execute(
            "SELECT body_json FROM decisions WHERE decision_id=?", (record.decision_id,)
        ).fetchone()
        if existing is not None:
            if existing["body_json"] == body_json:
                self._db.execute("COMMIT")
                return record
            raise LedgerError(f"conflicting re-append for {record.decision_id}")

        # Encrypt the sensitive payload; commit to it with an HMAC keyed by the
        # per-record data key. shred() deletes that key, so the retained
        # commitment cannot be recomputed from a guessed plaintext — erasure is
        # real, not a confirmable hash of the "deleted" data.
        data_key = ciphertext = sensitive_hash = None
        if sensitive is not None:
            data_key = Fernet.generate_key()
            payload = canonical_bytes(sensitive)
            sensitive_hash = "hmac-sha256:" + hmac.new(data_key, payload,
                                                       hashlib.sha256).hexdigest()
            ciphertext = Fernet(data_key).encrypt(payload)

        commitment = {"body": body, "sensitive_hash": sensitive_hash}
        entry_hash = chain_hash(prev_hash, commitment)
        signature = None
        if self._signing_key is not None:
            signature = self._signing_key.sign(entry_hash.encode()).hex()

        try:
            self._db.execute(
                """INSERT INTO decisions
                   (decision_id, run_id, subtask_id, node_id, trace_id, parent_id,
                    decision_type, verdict_token, ts_monotonic, tier, body_json,
                    sensitive_hash, prev_hash, entry_hash, signature)
                   VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (
                    record.decision_id, record.run_id, record.subtask_id,
                    record.node_id, record.trace_id, record.parent_decision_id,
                    record.decision_type.value, record.verdict_token,
                    record.ts_monotonic, int(record.tier),
                    body_json, sensitive_hash,
                    prev_hash, entry_hash, signature,
                ),
            )
            if sensitive is not None:
                self._db.execute(
                    "INSERT INTO keyring VALUES (?,?)", (record.decision_id, data_key)
                )
                self._db.execute(
                    "INSERT INTO blobs VALUES (?,?)", (record.decision_id, ciphertext)
                )
            self._db.execute("COMMIT")
        except sqlite3.IntegrityError as e:
            self._db.rollback()
            raise LedgerError(f"duplicate decision_id: {record.decision_id}") from e
        return record

    # --- read --------------------------------------------------------------

    def get(self, decision_id: str) -> Optional[DecisionRecord]:
        row = self._db.execute(
            "SELECT body_json FROM decisions WHERE decision_id=?", (decision_id,)
        ).fetchone()
        if row is None:
            return None
        return DecisionRecord.model_validate_json(row["body_json"])

    def query(
        self,
        run_id: Optional[str] = None,
        subtask_id: Optional[str] = None,
        node_id: Optional[str] = None,
        trace_id: Optional[str] = None,
        decision_type: Optional[str] = None,
    ) -> list[DecisionRecord]:
        clauses, params = [], []
        for col, val in (
            ("run_id", run_id), ("subtask_id", subtask_id), ("node_id", node_id),
            ("trace_id", trace_id), ("decision_type", decision_type),
        ):
            if val is not None:
                clauses.append(f"{col}=?")
                params.append(val)
        where = (" WHERE " + " AND ".join(clauses)) if clauses else ""
        rows = self._db.execute(
            f"SELECT body_json FROM decisions{where} ORDER BY seq", params
        ).fetchall()
        return [DecisionRecord.model_validate_json(r["body_json"]) for r in rows]

    def children(self, decision_id: str) -> list[DecisionRecord]:
        rows = self._db.execute(
            "SELECT body_json FROM decisions WHERE parent_id=? ORDER BY seq",
            (decision_id,),
        ).fetchall()
        return [DecisionRecord.model_validate_json(r["body_json"]) for r in rows]

    def __len__(self) -> int:
        return self._db.execute("SELECT COUNT(*) AS n FROM decisions").fetchone()["n"]

    # --- sensitive payloads + erasure -------------------------------------

    def read_sensitive(self, decision_id: str) -> Optional[dict[str, Any]]:
        import json

        krow = self._db.execute(
            "SELECT data_key FROM keyring WHERE decision_id=?", (decision_id,)
        ).fetchone()
        brow = self._db.execute(
            "SELECT ciphertext FROM blobs WHERE decision_id=?", (decision_id,)
        ).fetchone()
        if krow is None or brow is None:
            drow = self._db.execute(
                "SELECT shredded FROM decisions WHERE decision_id=?", (decision_id,)
            ).fetchone()
            if drow and drow["shredded"]:
                raise LedgerError(f"payload for {decision_id} was shredded")
            return None
        try:
            plain = Fernet(krow["data_key"]).decrypt(brow["ciphertext"])
        except InvalidToken as e:  # pragma: no cover
            raise LedgerError("payload key does not match ciphertext") from e
        return json.loads(plain)

    def shred(self, decision_id: str) -> None:
        """Erase a record's sensitive payload. The hash chain still verifies."""
        self._db.execute("BEGIN IMMEDIATE")  # all three or none: a half-shredded record lies
        try:
            self._db.execute("DELETE FROM keyring WHERE decision_id=?", (decision_id,))
            self._db.execute("DELETE FROM blobs WHERE decision_id=?", (decision_id,))
            self._db.execute(
                "UPDATE decisions SET shredded=1 WHERE decision_id=?", (decision_id,)
            )
            self._db.execute("COMMIT")
        except BaseException:
            if self._db.in_transaction:
                self._db.rollback()
            raise

    # --- integrity ---------------------------------------------------------

    def verify_chain(self, public_key: "Ed25519PublicKey | None" = None) -> bool:
        """Recompute the chain. Raise TamperError on the first broken link."""
        prev = None
        for row in self._db.execute(
            "SELECT decision_id, body_json, sensitive_hash, prev_hash, entry_hash, "
            "signature FROM decisions ORDER BY seq"
        ):
            import json

            body = json.loads(row["body_json"])
            commitment = {"body": body, "sensitive_hash": row["sensitive_hash"]}
            expect = chain_hash(prev, commitment)
            if row["prev_hash"] != prev:
                raise TamperError(f"prev_hash mismatch at {row['decision_id']}")
            if row["entry_hash"] != expect:
                raise TamperError(f"entry_hash mismatch at {row['decision_id']}")
            if public_key is not None and row["signature"]:
                try:
                    public_key.verify(bytes.fromhex(row["signature"]),
                                      row["entry_hash"].encode())
                except Exception as e:
                    raise TamperError(
                        f"signature invalid at {row['decision_id']}"
                    ) from e
            prev = row["entry_hash"]
        return True
