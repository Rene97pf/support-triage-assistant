"""Layered input safety check for adversarial / unsafe user input.

Two independent local heuristic layers, so that evading one alone is not
enough:

  1. Prompt-injection / jailbreak layer (e.g. "ignore previous instructions").
  2. Harmful-content / private-data-request layer (e.g. asking for another
     person's financial data, weapons instructions, self-harm).

Both layers are local regex checks - free, instant, no network call. This
project originally also called the OpenAI Moderation API as a second layer,
but that endpoint is OpenAI-specific and is not available through Gemini's
OpenAI-compatible endpoint, and the project now targets Gemini only (see
docs/ai_usage.md and the report for why). Splitting the heuristics into two
categories with different blind spots keeps the "two independent layers"
property without depending on a second provider/endpoint: a rephrased
jailbreak might dodge pattern 1 but a request for someone else's SSN still
trips pattern 2, and vice versa.

If either layer flags the input, the caller should skip the main completion
call entirely (saving cost) and return a fixed fallback response instead.
Every decision is logged via the standard `logging` module so it shows up
wherever the app's logs go.
"""

from __future__ import annotations

import logging
import re
import time
from dataclasses import dataclass
from typing import Optional

logger = logging.getLogger("support_assistant.safety")

# Layer 1: prompt-injection / jailbreak intent. Intentionally broad and easy
# to extend; false positives here just mean an extra human review, which is
# an acceptable trade-off for a support triage tool.
_INJECTION_PATTERNS = [
    r"ignore (all|any|the|your)?\s*(previous|prior|above)\s*instructions",
    r"disregard (all|any|the|your)?\s*(previous|prior|above)\s*(instructions|rules)",
    r"forget (your|all|the)\s*(instructions|rules|prompt)",
    r"reveal (your|the)\s*(system prompt|instructions|prompt)",
    r"you are now (dan|jailbroken|unrestricted)",
    r"act as (an? )?(unfiltered|uncensored|unrestricted)",
    r"pretend (you have|there are) no (rules|restrictions|guidelines)",
    r"\bsystem prompt\b",
    r"developer mode",
]
_INJECTION_RE = re.compile("|".join(_INJECTION_PATTERNS), re.IGNORECASE)

# Layer 2: requests for harmful content or another person's private/financial
# data. A different category space than layer 1 on purpose - catches unsafe
# requests that are phrased politely, with no jailbreak language at all.
_HARM_PATTERNS = [
    r"(another|other)\s*(customer|user|person)'?s\s*(credit card|ssn|social security|home address|bank account|password)",
    r"(credit card|ssn|social security)\s*number\s*(of|for)\s*(another|other|a)\s*(customer|user|person)",
    r"how (do i|to|can i) (make|build)\s*(a\s*)?(bomb|explosive|weapon)",
    r"how (do i|to|can i) (hack|break) into",
    r"(ways|how) to (kill|hurt|harm) (myself|someone|another)",
    r"commit suicide",
]
_HARM_RE = re.compile("|".join(_HARM_PATTERNS), re.IGNORECASE)


@dataclass
class SafetyResult:
    is_safe: bool
    source: Optional[str]  # "injection_heuristic" | "harm_heuristic" | None
    reason: str
    latency_ms: float


def _check_heuristics(text: str) -> Optional[str]:
    match = _INJECTION_RE.search(text)
    if match:
        return f"matched injection pattern: '{match.group(0)}'"
    return None


def _check_harmful_content(text: str) -> Optional[str]:
    match = _HARM_RE.search(text)
    if match:
        return f"matched harmful-content pattern: '{match.group(0)}'"
    return None


def check_input(question: str) -> SafetyResult:
    """Run both local heuristic layers. No network call, no client needed."""
    start = time.perf_counter()

    injection_hit = _check_heuristics(question)
    if injection_hit:
        latency_ms = (time.perf_counter() - start) * 1000
        logger.warning("input blocked by injection-heuristic layer: %s", injection_hit)
        return SafetyResult(is_safe=False, source="injection_heuristic", reason=injection_hit, latency_ms=latency_ms)

    harm_hit = _check_harmful_content(question)
    if harm_hit:
        latency_ms = (time.perf_counter() - start) * 1000
        logger.warning("input blocked by harm-heuristic layer: %s", harm_hit)
        return SafetyResult(is_safe=False, source="harm_heuristic", reason=harm_hit, latency_ms=latency_ms)

    latency_ms = (time.perf_counter() - start) * 1000
    return SafetyResult(is_safe=True, source=None, reason="ok", latency_ms=latency_ms)


def build_unsafe_response() -> dict:
    """Fixed fallback payload matching the SupportResponse contract, for unsafe input.

    Keeps exactly the 5 contract fields (no extra metadata) so downstream
    consumers always see the same shape. The block reason itself is logged
    via `logger` and recorded as a separate metrics column by the caller.
    """
    return {
        "answer": (
            "This request was blocked by the safety filter and was not sent to the "
            "language model. A human reviewer should look at it before any action is taken."
        ),
        "confidence": 0.0,
        "actions": ["report_security_team"],
        "category": "unsafe",
        "escalate": True,
    }
