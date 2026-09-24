"""Build a ModelProvider by name, wiring env-based credentials by default."""

from __future__ import annotations

from typing import Any

from cairn.providers.anthropic import AnthropicProvider
from cairn.providers.base import ModelProvider, ProviderError
from cairn.providers.bedrock import BedrockProvider
from cairn.providers.openai import OpenAIProvider
from cairn.providers.stub import StubProvider

_REGISTRY: dict[str, type[ModelProvider]] = {
    "stub": StubProvider,
    "anthropic": AnthropicProvider,
    "openai": OpenAIProvider,
    "bedrock": BedrockProvider,
}


def make_provider(name: str, **cfg: Any) -> ModelProvider:
    """Instantiate the named provider. `cfg` is forwarded to its constructor;
    the real adapters fall back to the usual env vars for API keys when not
    given. Raises ProviderError for an unknown name."""
    try:
        cls = _REGISTRY[name]
    except KeyError as exc:
        raise ProviderError(
            f"unknown provider {name!r}; choose one of {sorted(_REGISTRY)}"
        ) from exc
    return cls(**cfg)
