"""A deterministic, network-free ModelProvider for tests and dry runs.

Each call is answered from a scripted map keyed on the last user message (or
an explicit `script_key` in `provider_options`), falling back to a fixed echo
when no script entry matches. Every call is recorded on `self.calls` so tests
can assert what a caller sent without reaching into internals.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Optional, Union

from cairn.providers.base import (
    Completion,
    Message,
    ModelProvider,
    StructuredOutputError,
    ToolSpec,
    Usage,
)

# A scripted answer is either plain text, or a dict with optional "text" and
# "structured" keys — the caller decides what a given script_key produces.
ScriptedAnswer = Union[str, dict[str, Any]]


def _validate_structured(schema: dict, obj: Any) -> None:
    """Raise StructuredOutputError unless `obj` satisfies `schema`."""
    if not isinstance(obj, dict):
        raise StructuredOutputError(
            f"structured output must be an object, got {type(obj).__name__}"
        )
    try:
        import jsonschema
    except ImportError:
        for required_key in schema.get("required", []):
            if required_key not in obj:
                raise StructuredOutputError(f"missing required key {required_key!r}")
        return
    try:
        jsonschema.validate(instance=obj, schema=schema)
    except jsonschema.ValidationError as exc:
        raise StructuredOutputError(str(exc)) from exc


def _word_count(text: str) -> int:
    return len(text.split())


_TYPE_FILLERS: dict[str, Any] = {
    "string": "",
    "integer": 0,
    "number": 0,
    "boolean": False,
    "array": [],
    "object": {},
}


def _fill_required(schema: dict) -> dict:
    """A minimal object satisfying `schema`'s required keys and their
    declared types, used when a script doesn't specify its own structured
    answer."""
    properties = schema.get("properties", {})
    return {
        key: _TYPE_FILLERS.get(properties.get(key, {}).get("type"), None)
        for key in schema.get("required", [])
    }


@dataclass
class StubProvider(ModelProvider):
    """Scripted, offline ModelProvider. Never touches the network."""

    model_name: str = "stub-1"
    scripted: dict[str, ScriptedAnswer] = field(default_factory=dict)
    default_text: str = "stub response"
    billing_mode: str = "api"
    calls: list[dict[str, Any]] = field(default_factory=list, init=False, repr=False)

    @property
    def name(self) -> str:
        return "stub"

    def _key_for(
        self, messages: list[Message], provider_options: Optional[dict[str, Any]]
    ) -> Optional[str]:
        if provider_options and "script_key" in provider_options:
            return provider_options["script_key"]
        for message in reversed(messages):
            if message.role == "user":
                return message.content
        return None

    def complete(
        self,
        messages: list[Message],
        *,
        model: str,
        tools: Optional[list[ToolSpec]] = None,
        response_schema: Optional[dict] = None,
        max_tokens: Optional[int] = None,
        temperature: Optional[float] = None,
        provider_options: Optional[dict[str, Any]] = None,
    ) -> Completion:
        key = self._key_for(messages, provider_options)
        answer = self.scripted.get(key) if key is not None else None

        if isinstance(answer, str):
            text, structured = answer, None
        elif isinstance(answer, dict):
            text = answer.get("text", self.default_text)
            structured = answer.get("structured")
        else:
            text, structured = self.default_text, None

        if response_schema is not None:
            if structured is None:
                structured = _fill_required(response_schema)
            _validate_structured(response_schema, structured)

        usage = Usage(
            input_tokens=sum(_word_count(m.content) for m in messages),
            output_tokens=_word_count(text),
        )

        self.calls.append(
            {
                "messages": list(messages),
                "model": model,
                "tools": list(tools) if tools else [],
                "response_schema": response_schema,
                "max_tokens": max_tokens,
                "temperature": temperature,
                "provider_options": provider_options,
                "key": key,
            }
        )

        return Completion(
            text=text,
            model=model or self.model_name,
            usage=usage,
            structured=structured,
        )
