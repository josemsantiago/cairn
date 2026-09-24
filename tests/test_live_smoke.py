"""Live smoke tests for the real provider adapters. Skipped unless a key is set,
so the default suite stays offline. Run with ANTHROPIC_API_KEY / OPENAI_API_KEY
present to confirm the live path end to end."""

import os

import pytest

from cairn.providers import Message, make_provider

_STRUCT = {"type": "object", "properties": {"ok": {"type": "boolean"}},
           "required": ["ok"]}


@pytest.mark.skipif(not os.getenv("ANTHROPIC_API_KEY"), reason="no ANTHROPIC_API_KEY")
def test_anthropic_completes():
    p = make_provider("anthropic")
    c = p.complete([Message("user", "Reply with the word ok.")],
                   model=os.getenv("CAIRN_SMOKE_ANTHROPIC_MODEL", "claude-haiku-4-5"),
                   max_tokens=16)
    assert c.text.strip()


@pytest.mark.skipif(not os.getenv("OPENAI_API_KEY"), reason="no OPENAI_API_KEY")
def test_openai_structured_output():
    p = make_provider("openai")
    c = p.complete([Message("user", "Return {\"ok\": true}.")],
                   model=os.getenv("CAIRN_SMOKE_OPENAI_MODEL", "gpt-4.1-mini"),
                   response_schema=_STRUCT, max_tokens=64)
    assert c.structured and "ok" in c.structured
