"""Entry point: take a support question, return a validated JSON response.

Usage:
    python -m src.run_query "My invoice shows a charge I don't recognize"
    python -m src.run_query --mock "any question"          # no API call, no cost
    python -m src.run_query --model gemini-2.5-pro "..."

Provider: Gemini, called through Google's OpenAI-compatible endpoint (same
`openai` SDK, pointed at a different base_url/key - no extra SDK needed).
The assignment is written around the OpenAI API; this project switched to
Gemini-only because the available OpenAI account's card was rejected when
adding billing credits, so no OpenAI call could ever succeed end-to-end.
See docs/ai_usage.md and the report for the full reasoning behind that
trade-off. The architecture (schema, validation, metrics, safety) is
provider-agnostic and would need only `_get_client`/`_call_model` changed to
point back at OpenAI if billing is sorted out later.

Every call (real or blocked-by-safety) appends one row to metrics/metrics.csv.
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import sys
import time
from datetime import datetime, timezone

from dotenv import load_dotenv

from src import safety
from src.metrics import log_metrics
from src.pricing import compute_cost_usd
from src.prompt_builder import build_messages
from src.schema import validate_response

logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
logger = logging.getLogger("support_assistant.run_query")

ERROR_FALLBACK = {
    "answer": "The assistant could not produce a usable answer for this request. Please retry or escalate manually.",
    "confidence": 0.0,
    "actions": ["retry_later"],
    "category": "general",
    "escalate": True,
}

_MOCK_USAGE = {"prompt_tokens": 180, "completion_tokens": 60, "total_tokens": 240}

GEMINI_BASE_URL = "https://generativelanguage.googleapis.com/v1beta/openai/"
DEFAULT_MODEL = "gemini-2.5-flash"


def _mock_complete(question: str) -> tuple[dict, dict]:
    """Deterministic stand-in for the API call. Used by --mock and by tests."""
    payload = {
        "answer": f"[mock] Acknowledged the question: '{question[:80]}'. No real model was called.",
        "confidence": 0.5,
        "actions": ["no_action_needed"],
        "category": "general",
        "escalate": False,
    }
    return payload, dict(_MOCK_USAGE)


def _get_client():
    from openai import OpenAI

    api_key = os.environ.get("GEMINI_API_KEY")
    if not api_key:
        raise RuntimeError(
            "GEMINI_API_KEY is not set. Copy .env.example to .env and fill it in, "
            "or pass --mock to run without calling the API."
        )
    return OpenAI(api_key=api_key, base_url=GEMINI_BASE_URL)


def _call_model(client, question: str, model: str) -> tuple[dict, dict]:
    messages = build_messages(question)
    temperature = float(os.environ.get("GEMINI_TEMPERATURE", "0.2"))
    max_tokens = int(os.environ.get("GEMINI_MAX_OUTPUT_TOKENS", "400"))

    # Gemini's OpenAI-compat layer documents basic json_object mode, not
    # strict json_schema, so the contract is enforced via the prompt
    # instructions plus the Pydantic re-validation that always runs below.
    response = client.chat.completions.create(
        model=model,
        messages=messages,
        temperature=temperature,
        max_tokens=max_tokens,
        response_format={"type": "json_object"},
    )
    content = response.choices[0].message.content
    payload = json.loads(content)
    usage = {
        "prompt_tokens": response.usage.prompt_tokens,
        "completion_tokens": response.usage.completion_tokens,
        "total_tokens": response.usage.total_tokens,
    }
    return payload, usage


def answer_question(
    question: str,
    mock: bool = False,
    model: str | None = None,
    metrics_path=None,
) -> dict:
    """Run the full pipeline for one question. Returns the contract dict.

    Side effect: appends one row to metrics/metrics.csv (or `metrics_path`,
    e.g. a tmp_path in tests) regardless of outcome (safe/unsafe/ok/error),
    so usage is always auditable.
    """
    metrics_kwargs = {} if metrics_path is None else {"path": metrics_path}
    model = model or os.environ.get("GEMINI_MODEL") or DEFAULT_MODEL
    start = time.perf_counter()
    timestamp = datetime.now(timezone.utc).isoformat()

    if not mock:
        # Safety check is pure local heuristics - no client/network needed,
        # so an unsafe input never even requires a configured API key.
        safety_result = safety.check_input(question)
        if not safety_result.is_safe:
            result = safety.build_unsafe_response()
            latency_ms = (time.perf_counter() - start) * 1000
            log_metrics(
                {
                    "timestamp": timestamp,
                    "question": question,
                    "model": model,
                    "technique": "few-shot",
                    "tokens_prompt": 0,
                    "tokens_completion": 0,
                    "total_tokens": 0,
                    "latency_ms": round(latency_ms, 2),
                    "estimated_cost_usd": 0.0,
                    "safety_blocked": True,
                    "safety_reason": safety_result.reason,
                    "status": "blocked",
                },
                **metrics_kwargs,
            )
            return result

    status = "ok"
    safety_reason = ""
    try:
        if mock:
            payload, usage = _mock_complete(question)
        else:
            client = _get_client()
            payload, usage = _call_model(client, question, model)
        validated = validate_response(payload)
        result = validated.model_dump()
        cost = 0.0 if mock else compute_cost_usd(model, usage["prompt_tokens"], usage["completion_tokens"])
    except Exception as exc:  # noqa: BLE001 - any failure here must degrade gracefully
        logger.error("answer_question failed, returning fallback: %s", exc)
        status = "error"
        safety_reason = str(exc)
        result = dict(ERROR_FALLBACK)
        usage = {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0}
        cost = 0.0

    latency_ms = (time.perf_counter() - start) * 1000
    log_metrics(
        {
            "timestamp": timestamp,
            "question": question,
            "model": "mock" if mock else model,
            "technique": "few-shot",
            "tokens_prompt": usage["prompt_tokens"],
            "tokens_completion": usage["completion_tokens"],
            "total_tokens": usage["total_tokens"],
            "latency_ms": round(latency_ms, 2),
            "estimated_cost_usd": cost,
            "safety_blocked": False,
            "safety_reason": safety_reason,
            "status": status,
        },
        **metrics_kwargs,
    )
    return result


def main(argv: list[str] | None = None) -> int:
    load_dotenv()
    parser = argparse.ArgumentParser(description="Ask the support assistant a question.")
    parser.add_argument("question", help="The customer's question, as free text.")
    parser.add_argument("--mock", action="store_true", help="Skip the real API call (no cost, no key needed).")
    parser.add_argument("--model", default=None, help="Override the model (default: env GEMINI_MODEL or gemini-2.5-flash).")
    args = parser.parse_args(argv)

    result = answer_question(args.question, mock=args.mock, model=args.model)
    print(json.dumps(result, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
