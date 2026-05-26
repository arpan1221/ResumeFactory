"""Shared Anthropic client.

All LLM calls in this codebase go through this module. It owns:
  - the Anthropic client instance
  - prompt caching markers
  - retries with exponential backoff
  - per-call cost and token logging
  - tolerant JSON parsing for agent responses

Never `from anthropic import ...` outside this file.
"""

from __future__ import annotations

import json
import logging
from typing import Any

from anthropic import Anthropic
from tenacity import retry, retry_if_exception_type, stop_after_attempt, wait_exponential

from app.config import get_settings

log = logging.getLogger(__name__)


def strip_code_fences(text: str) -> str:
    """Strip a single ``` ... ``` wrapper if present."""
    text = text.strip()
    if text.startswith("```"):
        lines = text.splitlines()
        lines = lines[1:]
        if lines and lines[-1].strip() == "```":
            lines = lines[:-1]
        text = "\n".join(lines)
    return text


def extract_first_json_object(text: str) -> str | None:
    """Find the first balanced JSON object in `text`, respecting string escapes."""
    start = text.find("{")
    while start != -1:
        depth = 0
        in_string = False
        escape = False
        for i in range(start, len(text)):
            ch = text[i]
            if in_string:
                if escape:
                    escape = False
                elif ch == "\\":
                    escape = True
                elif ch == '"':
                    in_string = False
                continue
            if ch == '"':
                in_string = True
            elif ch == "{":
                depth += 1
            elif ch == "}":
                depth -= 1
                if depth == 0:
                    return text[start : i + 1]
        start = text.find("{", start + 1)
    return None


def parse_json_response(raw_text: str) -> dict[str, Any]:
    """Parse an agent response as JSON, tolerating fences and preamble prose.

    Raises ValueError if no parseable JSON object is found.
    """
    text = strip_code_fences(raw_text)
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        extracted = extract_first_json_object(text)
        if extracted is None:
            raise ValueError(f"no JSON object found. First 500 chars:\n{text[:500]}") from None
        try:
            return json.loads(extracted)
        except json.JSONDecodeError as exc:
            raise ValueError(
                f"extracted JSON failed to parse: {exc}. First 500 chars:\n{text[:500]}"
            ) from exc

_client: Anthropic | None = None


def _get_client() -> Anthropic:
    global _client
    if _client is None:
        _client = Anthropic(api_key=get_settings().anthropic_api_key)
    return _client


# Approximate Sonnet 4.7 list prices (USD per million tokens). Update if Anthropic changes them.
PRICE_INPUT_PER_MTOK = 3.0
PRICE_OUTPUT_PER_MTOK = 15.0
PRICE_CACHE_READ_PER_MTOK = 0.30
PRICE_CACHE_WRITE_PER_MTOK = 3.75


def _estimate_cost(usage: Any) -> float:
    if usage is None:
        return 0.0
    inp = getattr(usage, "input_tokens", 0)
    out = getattr(usage, "output_tokens", 0)
    cache_read = getattr(usage, "cache_read_input_tokens", 0) or 0
    cache_write = getattr(usage, "cache_creation_input_tokens", 0) or 0
    return (
        inp * PRICE_INPUT_PER_MTOK / 1_000_000
        + out * PRICE_OUTPUT_PER_MTOK / 1_000_000
        + cache_read * PRICE_CACHE_READ_PER_MTOK / 1_000_000
        + cache_write * PRICE_CACHE_WRITE_PER_MTOK / 1_000_000
    )


@retry(
    stop=stop_after_attempt(3),
    wait=wait_exponential(multiplier=1, min=1, max=10),
    retry=retry_if_exception_type(Exception),
    reraise=True,
)
def call(
    *,
    model: str,
    system: list[dict] | str,
    messages: list[dict],
    max_tokens: int = 4096,
    temperature: float = 0.2,
    tool_choice: dict | None = None,
    tools: list[dict] | None = None,
) -> Any:
    """Make a Messages API call.

    `system` may be a string (no caching) or a list of blocks (some with
    `cache_control={"type": "ephemeral"}`) to enable prompt caching.
    """
    client = _get_client()
    kwargs: dict[str, Any] = {
        "model": model,
        "max_tokens": max_tokens,
        "temperature": temperature,
        "messages": messages,
    }
    if system is not None:
        kwargs["system"] = system
    if tools is not None:
        kwargs["tools"] = tools
    if tool_choice is not None:
        kwargs["tool_choice"] = tool_choice

    resp = client.messages.create(**kwargs)

    cost = _estimate_cost(getattr(resp, "usage", None))
    log.info(
        "anthropic call model=%s in=%d out=%d cache_read=%d cache_write=%d cost=$%.4f",
        model,
        getattr(resp.usage, "input_tokens", 0),
        getattr(resp.usage, "output_tokens", 0),
        getattr(resp.usage, "cache_read_input_tokens", 0) or 0,
        getattr(resp.usage, "cache_creation_input_tokens", 0) or 0,
        cost,
    )
    return resp


def extract_text(resp: Any) -> str:
    """Pull plain text out of a Messages response.

    Handles the typical case (single text block). For tool-use responses
    the caller should inspect resp.content directly.
    """
    parts = []
    for block in resp.content:
        if getattr(block, "type", None) == "text":
            parts.append(block.text)
    return "\n".join(parts)


# ---------- Batches API (ADR-008) ----------


def build_message_params(
    *,
    model: str,
    system: list[dict] | str,
    messages: list[dict],
    max_tokens: int = 4096,
    temperature: float = 0.2,
) -> dict[str, Any]:
    """Construct the `params` dict that goes into a batch Request.

    Same shape as `messages.create(**params)`. Callers should use this so the
    sync path and batch path stay in sync.
    """
    params: dict[str, Any] = {
        "model": model,
        "max_tokens": max_tokens,
        "temperature": temperature,
        "messages": messages,
    }
    if system is not None:
        params["system"] = system
    return params


def submit_batch(requests: list[dict[str, Any]]) -> Any:
    """Submit a list of `{custom_id, params}` requests as a single batch.

    Returns the Anthropic batch object (with `.id`, `.processing_status`, etc.).
    Raises on submission failure — caller handles retry.
    """
    client = _get_client()
    log.info("submitting batch with %d requests", len(requests))
    batch = client.messages.batches.create(requests=requests)
    log.info("batch %s submitted, status=%s", batch.id, batch.processing_status)
    return batch


def retrieve_batch(anthropic_batch_id: str) -> Any:
    client = _get_client()
    return client.messages.batches.retrieve(anthropic_batch_id)


def iter_batch_results(anthropic_batch_id: str) -> Any:
    """Stream the per-request results of a completed batch.

    Yields objects with `.custom_id` and `.result` (which has `.type` ==
    'succeeded' | 'errored' | 'canceled' | 'expired'). On `succeeded`,
    `.result.message` is the standard Messages response.
    """
    client = _get_client()
    return client.messages.batches.results(anthropic_batch_id)


def estimate_cost(usage: Any) -> float:
    """Public alias of the internal cost estimator (for batch result accounting)."""
    return _estimate_cost(usage)
