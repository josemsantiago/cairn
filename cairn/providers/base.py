"""The model-provider port. One interface; Anthropic, OpenAI, Bedrock, or a stub
behind it.

The abstraction rule (from the research): abstract the model, not the
infrastructure, and keep per-provider power reachable. So `complete` takes a
portable core plus a `provider_options` passthrough, and structured output is a
first-class argument because every major provider now supports it — but each
adapter validates the returned object against the schema in *our* code before
the caller trusts it, since the providers disagree on how strict they are.
"""

from __future__ import annotations

import abc
from dataclasses import dataclass, field
from typing import Any, Optional


class ProviderError(Exception):
    """A provider call failed in a way the caller should handle."""


class StructuredOutputError(ProviderError):
    """The model's output did not validate against the requested schema."""


@dataclass(frozen=True)
class Message:
    role: str  # "system" | "user" | "assistant" | "tool"
    content: str


@dataclass(frozen=True)
class ToolSpec:
    name: str
    description: str
    input_schema: dict


@dataclass(frozen=True)
class Usage:
    input_tokens: int = 0
    output_tokens: int = 0
    cached_input_tokens: int = 0


@dataclass(frozen=True)
class Completion:
    text: str
    model: str
    usage: Usage = field(default_factory=Usage)
    structured: Optional[dict] = None
    tool_calls: tuple[dict, ...] = ()
    finish_reason: str = "stop"


class ModelProvider(abc.ABC):
    """What every adapter implements. Keep it small and swappable."""

    #: "api" | "subscription" | "bedrock" — the router needs this for cost logic
    billing_mode: str = "api"

    @property
    @abc.abstractmethod
    def name(self) -> str: ...

    @abc.abstractmethod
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
        """Run one completion. When `response_schema` is given, the adapter must
        populate `Completion.structured` and validate it, or raise
        StructuredOutputError."""
