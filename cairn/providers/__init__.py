"""Model-provider port: one interface, several thin adapters, and a
deterministic stub for tests. See `base.py` for the contract every adapter
implements.
"""

from __future__ import annotations

from cairn.providers.anthropic import AnthropicProvider
from cairn.providers.base import (
    Completion,
    Message,
    ModelProvider,
    ProviderError,
    StructuredOutputError,
    ToolSpec,
    Usage,
)
from cairn.providers.bedrock import BedrockProvider
from cairn.providers.factory import make_provider
from cairn.providers.openai import OpenAIProvider
from cairn.providers.pricing import cost_millicents
from cairn.providers.stub import StubProvider

__all__ = [
    "ModelProvider",
    "Message",
    "ToolSpec",
    "Completion",
    "Usage",
    "ProviderError",
    "StructuredOutputError",
    "StubProvider",
    "AnthropicProvider",
    "OpenAIProvider",
    "BedrockProvider",
    "make_provider",
    "cost_millicents",
]
