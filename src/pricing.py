"""Cost estimation for Gemini API calls.

Prices are USD per 1,000,000 tokens, matching how Gemini publishes pricing.
They are a point-in-time snapshot (see README) and are deliberately kept in
one place so they can be updated without touching call sites.
"""

from __future__ import annotations

# {model: (input_price_per_1m, output_price_per_1m)}
PRICING_USD_PER_1M_TOKENS = {
    "gemini-2.0-flash": (0.10, 0.40),
    "gemini-2.5-flash": (0.30, 2.50),
    "gemini-2.5-pro": (1.25, 10.00),
}


class UnknownModelPricingError(KeyError):
    pass


def compute_cost_usd(model: str, prompt_tokens: int, completion_tokens: int) -> float:
    """Estimate the USD cost of one call from its token usage.

    Raises UnknownModelPricingError if the model has no entry in the pricing
    table, so a silent $0.00 never gets logged for an unrecognized model.
    """
    if model not in PRICING_USD_PER_1M_TOKENS:
        raise UnknownModelPricingError(
            f"No pricing entry for model '{model}'. Add it to PRICING_USD_PER_1M_TOKENS."
        )
    input_price, output_price = PRICING_USD_PER_1M_TOKENS[model]
    cost = (prompt_tokens / 1_000_000) * input_price + (
        completion_tokens / 1_000_000
    ) * output_price
    return round(cost, 8)
