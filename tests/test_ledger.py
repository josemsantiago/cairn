import pytest

from cairn.errors import LedgerError, TamperError
from cairn.ledger import Ledger
from cairn.types import DecisionRecord, DecisionType, InputRef, TrustLevel


def _rec(did, run="run1", **kw):
    return DecisionRecord(
        decision_id=did, run_id=run, decision_type=DecisionType.ROUTE,
        verdict_token="ROUTE:implementer", ts_monotonic=kw.pop("ts", 1), **kw
    )


def test_append_and_query_by_join_key():
    led = Ledger()
    led.append(_rec("d1", subtask_id="s1"))
    led.append(_rec("d2", subtask_id="s2"))
    got = led.query(subtask_id="s1")
    assert [r.decision_id for r in got] == ["d1"]


def test_chain_verifies_and_detects_tampering():
    led = Ledger()
    led.append(_rec("d1"))
    led.append(_rec("d2", ts=2))
    assert led.verify_chain() is True
    led._db.execute("UPDATE decisions SET verdict_token='ROUTE:evil' WHERE decision_id='d1'")
    # body_json still original, but flip it to simulate edit
    led._db.execute(
        "UPDATE decisions SET body_json=replace(body_json,'implementer','evil') "
        "WHERE decision_id='d1'"
    )
    led._db.commit()
    with pytest.raises(TamperError):
        led.verify_chain()


def test_identical_reappend_is_idempotent():
    led = Ledger()
    led.append(_rec("d1"))
    led.append(_rec("d1"))          # replay of a deterministic step: no-op
    assert len(led) == 1


def test_conflicting_reappend_under_same_id_is_rejected():
    led = Ledger()
    led.append(_rec("d1"))
    with pytest.raises(LedgerError, match="conflicting"):
        led.append(_rec("d1", subtask_id="different-body"))


def test_crypto_shredding_erases_payload_but_keeps_the_chain():
    led = Ledger()
    led.append(_rec("d1", inputs=[InputRef(value_summary="ticket", source="jira",
                                           trust=TrustLevel.UNTRUSTED)]),
               sensitive={"raw_ticket_body": "user PII here"})
    assert led.read_sensitive("d1") == {"raw_ticket_body": "user PII here"}
    led.shred("d1")
    assert led.verify_chain() is True           # chain survives erasure
    with pytest.raises(LedgerError):
        led.read_sensitive("d1")                # payload is gone


def test_shred_leaves_no_recomputable_plaintext_hash():
    # The retained commitment is HMAC-keyed by the shredded key, so guessing the
    # erased plaintext and re-hashing it cannot confirm the content.
    from cairn.canon import content_hash
    led = Ledger()
    secret = {"email": "alice@example.com"}
    led.append(_rec("d1"), sensitive=secret)
    row = led._db.execute(
        "SELECT sensitive_hash FROM decisions WHERE decision_id='d1'"
    ).fetchone()
    led.shred("d1")
    assert led.verify_chain() is True
    assert content_hash(secret) != row["sensitive_hash"]
