"""Thin OpenAI adapter.

The `openai` SDK is imported lazily inside `__init__`, so importing this
module never requires the package to be installed — only constructing an
`OpenAIProvider` does. Structured output uses `response_format`
(json_schema); the result is re-validated in this file, since `strict` mode
is a best-effort constraint on the provider's side, not a guarantee.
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


class OpenAIProvider(ModelProvider):
    billing_mode = "api"

    def __init__(self, api_key: Optional[str] = None):
        try:
            import openai
        except ImportError as exc:
            raise ProviderError("openai package is not installed") from exc
        key = api_key or os.environ.get("OPENAI_API_KEY")
        if not key:
            raise ProviderError("no OpenAI API key: pass api_key or set OPENAI_API_KEY")
        self._client = openai.OpenAI(api_key=key)

    @property
    def name(self) -> str:
        return "openai"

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
        opts = dict(provider_options or {})
        strict = opts.pop("strict", True)

        kwargs: dict[str, Any] = {
            "model": model,
            "messages": [{"role": m.role, "content": m.content} for m in messages],
        }
        if max_tokens is not None:
            kwargs["max_completion_tokens"] = max_tokens
        if temperature is not None:
            kwargs["temperature"] = temperature
        if tools:
            kwargs["tools"] = [
                {
                    "type": "function",
                    "function": {
                        "name": t.name,
                        "description": t.description,
                        "parameters": t.input_schema,
                    },
                }
                for t in tools
            ]
        if response_schema is not None:
            kwargs["response_format"] = {
                "type": "json_schema",
                "json_schema": {"name": "response", "schema": response_schema, "strict": strict},
            }
        kwargs.update(opts)

        response = self._client.chat.completions.create(**kwargs)
        choice = response.choices[0]
        text = choice.message.content or ""
        usage = Usage(
            input_tokens=response.usage.prompt_tokens,
            output_tokens=response.usage.completion_tokens,
        )

        structured = None
        if response_schema is not None:
            structured = _parse_and_validate(text, response_schema)

        tool_calls = tuple(
            {"name": call.function.name, "input": json.loads(call.function.arguments)}
            for call in (choice.message.tool_calls or [])
        )

        return Completion(
            text=text,
            model=response.model,
            usage=usage,
            structured=structured,
            tool_calls=tool_calls,
            finish_reason=choice.finish_reason or "stop",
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
