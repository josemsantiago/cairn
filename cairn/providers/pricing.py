"""Integer cost accounting for model calls.

Prices are millicents per 1000 tokens (1 millicent = 1/1000 US cent), kept as
ints so a cost never needs to be re-derived from a float. An unknown model
costs 0 rather than raising — routing and ledger code must not crash because
a price table lagged a model release.
"""

from __future__ import annotations

from typing import NamedTuple

from cairn.providers.base import Usage


class ModelPrice(NamedTuple):
    input_per_1k: int   # millicents per 1000 input tokens
    output_per_1k: int  # millicents per 1000 output tokens


# Spot-checked, order-of-magnitude prices as of the model's release pricing
# page; re-price when a vendor changes rates. Millicents per 1k tokens.
PRICE_TABLE: dict[str, ModelPrice] = {
    # Anthropic
    "claude-opus-4-6": ModelPrice(input_per_1k=1500, output_per_1k=7500),
    "claude-sonnet-4-6": ModelPrice(input_per_1k=300, output_per_1k=1500),
    "claude-haiku-4-6": ModelPrice(input_per_1k=80, output_per_1k=400),
    # OpenAI
    "gpt-4o": ModelPrice(input_per_1k=250, output_per_1k=1000),
    "gpt-4o-mini": ModelPrice(input_per_1k=15, output_per_1k=60),
    "o3": ModelPrice(input_per_1k=1000, output_per_1k=4000),
    # Bedrock (same underlying models, Bedrock's per-token rate)
    "bedrock/anthropic.claude-3-5-sonnet": ModelPrice(input_per_1k=300, output_per_1k=1500),
    "bedrock/meta.llama3-1-70b-instruct": ModelPrice(input_per_1k=99, output_per_1k=99),
}


def cost_millicents(model: str, usage: Usage) -> int:
    """Cost of one completion in integer millicents. Unknown model -> 0."""
    price = PRICE_TABLE.get(model)
    if price is None:
        return 0
    input_cost = (usage.input_tokens * price.input_per_1k) // 1000
    output_cost = (usage.output_tokens * price.output_per_1k) // 1000
    return input_cost + output_cost
