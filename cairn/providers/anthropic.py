"""Thin Anthropic adapter.

The `anthropic` SDK is imported lazily inside `__init__`, so importing this
module never requires the package to be installed — only constructing an
`AnthropicProvider` does. Structured output uses `output_config.format`
(json_schema); the result is re-validated in this file before it reaches the
caller, since the provider's own enforcement is best-effort.
"""

from __future__ import annotations

import json
import os
from typing import Any, Optional

from cairn.providers.base import (
    Completion,
    Message,
    ModelProvider,
    ProviderError,
    StructuredOutputError,
    ToolSpec,
    Usage,
)


class AnthropicProvider(ModelProvider):
    billing_mode = "api"

    def __init__(self, api_key: Optional[str] = None):
        try:
            import anthropic
        except ImportError as exc:
            raise ProviderError("anthropic package is not installed") from exc
        key = api_key or os.environ.get("ANTHROPIC_API_KEY")
        if not key:
            raise ProviderError("no Anthropic API key: pass api_key or set ANTHROPIC_API_KEY")
        self._client = anthropic.Anthropic(api_key=key)

    @property
    def name(self) -> str:
        return "anthropic"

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
        system_parts = [m.content for m in messages if m.role == "system"]
        turns = [{"role": m.role, "content": m.content} for m in messages if m.role != "system"]

        kwargs: dict[str, Any] = {
            "model": model,
            "max_tokens": max_tokens or 1024,
            "messages": turns,
        }
        if system_parts:
            kwargs["system"] = "\n\n".join(system_parts)
        if temperature is not None:
            kwargs["temperature"] = temperature
        if tools:
            kwargs["tools"] = [
                {"name": t.name, "description": t.description, "input_schema": t.input_schema}
                for t in tools
            ]
        if response_schema is not None:
            kwargs["output_config"] = {
                "format": {"type": "json_schema", "schema": response_schema}
            }
        if provider_options:
            kwargs.update(provider_options)

        response = self._client.messages.create(**kwargs)

        text = "".join(
            block.text for block in response.content if block.type == "text"
        )
        tool_calls = tuple(
            {"name": block.name, "input": block.input}
            for block in response.content
            if block.type == "tool_use"
        )
        usage = Usage(
            input_tokens=response.usage.input_tokens,
            output_tokens=response.usage.output_tokens,
            cached_input_tokens=response.usage.cache_read_input_tokens or 0,
        )

        structured = None
        if response_schema is not None:
            structured = _parse_and_validate(text, response_schema)

        return Completion(
            text=text,
            model=response.model,
            usage=usage,
            structured=structured,
            tool_calls=tool_calls,
            finish_reason=response.stop_reason or "stop",
        )


def _parse_and_validate(text: str, schema: dict) -> dict:
    try:
        obj = json.loads(text)
    except json.JSONDecodeError as exc:
        raise StructuredOutputError(f"model output is not valid JSON: {exc}") from exc
    _validate(obj, schema)
    return obj


def _validate(obj: Any, schema: dict) -> None:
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
