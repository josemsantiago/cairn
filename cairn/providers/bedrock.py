"""Thin AWS Bedrock adapter, via the Converse API.

`boto3` is imported lazily inside `__init__`, so importing this module never
requires the package to be installed — only constructing a `BedrockProvider`
does. Bedrock hosts many model families behind one API, and not all of them
support a native JSON-schema response format, so structured output is
implemented the one way that works everywhere: a forced tool call. The
result is validated in this file regardless.
"""

from __future__ import annotations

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

_STRUCTURED_TOOL_NAME = "emit_structured_output"


class BedrockProvider(ModelProvider):
    billing_mode = "bedrock"

    def __init__(self, region_name: Optional[str] = None, profile_name: Optional[str] = None):
        try:
            import boto3
        except ImportError as exc:
            raise ProviderError("boto3 package is not installed") from exc

        region = region_name or os.environ.get("AWS_REGION") or os.environ.get("AWS_DEFAULT_REGION")
        session = boto3.Session(profile_name=profile_name) if profile_name else boto3.Session()
        self._client = session.client("bedrock-runtime", region_name=region)

    @property
    def name(self) -> str:
        return "bedrock"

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
        system = [{"text": m.content} for m in messages if m.role == "system"]
        turns = [
            {"role": m.role, "content": [{"text": m.content}]}
            for m in messages
            if m.role != "system"
        ]

        kwargs: dict[str, Any] = {"modelId": model, "messages": turns}
        if system:
            kwargs["system"] = system

        inference_config: dict[str, Any] = {}
        if max_tokens is not None:
            inference_config["maxTokens"] = max_tokens
        if temperature is not None:
            inference_config["temperature"] = temperature
        if inference_config:
            kwargs["inferenceConfig"] = inference_config

        tool_specs = [
            {
                "toolSpec": {
                    "name": t.name,
                    "description": t.description,
                    "inputSchema": {"json": t.input_schema},
                }
            }
            for t in (tools or [])
        ]
        if response_schema is not None:
            tool_specs.append(
                {
                    "toolSpec": {
                        "name": _STRUCTURED_TOOL_NAME,
                        "description": "Emit the final answer as JSON matching the required schema.",
                        "inputSchema": {"json": response_schema},
                    }
                }
            )
        if tool_specs:
            tool_config: dict[str, Any] = {"tools": tool_specs}
            if response_schema is not None:
                tool_config["toolChoice"] = {"tool": {"name": _STRUCTURED_TOOL_NAME}}
            kwargs["toolConfig"] = tool_config

        if provider_options:
            kwargs.update(provider_options)

        response = self._client.converse(**kwargs)

        blocks = response["output"]["message"]["content"]
        text = "".join(b["text"] for b in blocks if "text" in b)

        structured = None
        tool_calls: list[dict[str, Any]] = []
        for block in blocks:
            tool_use = block.get("toolUse")
            if tool_use is None:
                continue
            if tool_use["name"] == _STRUCTURED_TOOL_NAME:
                structured = tool_use["input"]
            else:
                tool_calls.append({"name": tool_use["name"], "input": tool_use["input"]})

        if response_schema is not None:
            _validate(structured, response_schema)

        usage_raw = response.get("usage", {})
        usage = Usage(
            input_tokens=usage_raw.get("inputTokens", 0),
            output_tokens=usage_raw.get("outputTokens", 0),
        )

        return Completion(
            text=text,
            model=model,
            usage=usage,
            structured=structured,
            tool_calls=tuple(tool_calls),
            finish_reason=response.get("stopReason", "stop"),
        )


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
