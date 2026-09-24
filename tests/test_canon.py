import pytest

from cairn.canon import NonCanonical, canonical_bytes, chain_hash, content_hash


def test_key_order_does_not_change_bytes():
    assert canonical_bytes({"b": 1, "a": 2}) == canonical_bytes({"a": 2, "b": 1})


def test_floats_are_refused():
    with pytest.raises(NonCanonical):
        content_hash({"score": 0.5})


def test_hash_is_stable_and_prefixed():
    h = content_hash({"x": [1, 2, 3]})
    assert h.startswith("sha256:")
    assert h == content_hash({"x": [1, 2, 3]})


def test_chain_hash_depends_on_predecessor():
    a = chain_hash(None, {"n": 1})
    b = chain_hash(a, {"n": 1})
    assert a != b
