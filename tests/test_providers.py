from __future__ import annotations

import pytest

from cairn.providers import Message, StructuredOutputError, StubProvider, cost_millicents
from cairn.providers.base import Usage

SCHEMA = {
    "type": "object",
    "properties": {"answer": {"type": "string"}},
    "required": ["answer"],
}


def _ask(text: str) -> list[Message]:
    return [Message(role="user", content=text)]


def test_same_input_yields_identical_completion():
    provider = StubProvider(scripted={"hi": "hello there"})
    first = provider.complete(_ask("hi"), model="stub-1")
    second = provider.complete(_ask("hi"), model="stub-1")
    assert first == second, "stub must be pure: same input, same output"


def test_unscripted_input_falls_back_to_default_text():
    provider = StubProvider(default_text="default answer")
    completion = provider.complete(_ask("anything"), model="stub-1")
    assert completion.text == "default answer"


def test_scripted_structured_output_populates_completion():
    provider = StubProvider(
        scripted={"extract": {"text": "ok", "structured": {"answer": "42"}}}
    )
    completion = provider.complete(_ask("extract"), model="stub-1", response_schema=SCHEMA)
    assert completion.structured == {"answer": "42"}


def test_structured_output_violating_schema_raises():
    provider = StubProvider(scripted={"extract": {"text": "ok", "structured": {}}})
    with pytest.raises(StructuredOutputError):
        provider.complete(_ask("extract"), model="stub-1", response_schema=SCHEMA)


def test_response_schema_without_scripted_structured_uses_filler_and_validates():
    # No "structured" key scripted: the stub must synthesize something that
    # satisfies the schema's required keys rather than crash.
    provider = StubProvider(scripted={"extract": "ok"})
    completion = provider.complete(_ask("extract"), model="stub-1", response_schema=SCHEMA)
    assert set(completion.structured) == {"answer"}


def test_call_log_records_every_request():
    provider = StubProvider()
    provider.complete(_ask("one"), model="stub-1")
    provider.complete(_ask("two"), model="stub-2")
    assert [call["key"] for call in provider.calls] == ["one", "two"]


def test_script_key_override_takes_precedence_over_last_user_message():
    provider = StubProvider(scripted={"forced": "forced answer"})
    completion = provider.complete(
        _ask("ignored text"), model="stub-1", provider_options={"script_key": "forced"}
    )
    assert completion.text == "forced answer"


def test_token_counts_are_deterministic_integers():
    provider = StubProvider(scripted={"count me please": "two words"})
    completion = provider.complete(_ask("count me please"), model="stub-1")
    assert completion.usage.input_tokens == 3
    assert completion.usage.output_tokens == 2
    assert isinstance(completion.usage.input_tokens, int)


def test_cost_millicents_known_model_is_positive():
    usage = Usage(input_tokens=1000, output_tokens=1000)
    assert cost_millicents("claude-sonnet-4-6", usage) == 300 + 1500


def test_cost_millicents_unknown_model_is_zero_not_a_crash():
    usage = Usage(input_tokens=1000, output_tokens=1000)
    assert cost_millicents("some-model-nobody-priced", usage) == 0


def test_cost_millicents_scales_with_token_count():
    price_at_1000 = cost_millicents("gpt-4o-mini", Usage(input_tokens=1000, output_tokens=0))
    price_at_2000 = cost_millicents("gpt-4o-mini", Usage(input_tokens=2000, output_tokens=0))
    assert price_at_2000 == price_at_1000 * 2
