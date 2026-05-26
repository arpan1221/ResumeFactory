"""Voyage AI embeddings wrapper.

Single source for embedding calls. Batches when possible, retries on
transient errors, and respects free-tier rate limits (3 RPM / 10K TPM)
via a module-level throttle. The throttle is conservative and adapts
when Voyage returns a 429 by sleeping the remaining minute window.
"""

from __future__ import annotations

import logging
import threading
import time
from collections import deque

import voyageai
from tenacity import retry, retry_if_exception_type, stop_after_attempt, wait_exponential

from app.config import get_settings

log = logging.getLogger(__name__)

# Free-tier limits per Voyage docs. Conservative to stay under.
_RPM_LIMIT = 3
_TPM_LIMIT = 10_000
_WINDOW_SEC = 60.0
# Approx chars-per-token. Voyage uses BPE; ~4 chars/token is a safe estimate
# for English text. We bias slightly high (3.5) to undercount tokens => sleep more.
_CHARS_PER_TOKEN = 3.5
# Max tokens we will send in a single request (well under TPM ceiling).
_MAX_BATCH_TOKENS = 8_000

_client: voyageai.Client | None = None
_lock = threading.Lock()
_request_log: deque[tuple[float, int]] = deque()  # (timestamp, tokens)


def _get_client() -> voyageai.Client:
    global _client
    if _client is None:
        _client = voyageai.Client(api_key=get_settings().voyage_api_key)
    return _client


def _estimate_tokens(texts: list[str]) -> int:
    return sum(max(1, int(len(t) / _CHARS_PER_TOKEN)) for t in texts)


def _wait_for_capacity(tokens_needed: int) -> None:
    """Sleep until both RPM and TPM windows can accept a request of this size."""
    while True:
        with _lock:
            now = time.monotonic()
            # Drop entries older than the window.
            while _request_log and now - _request_log[0][0] >= _WINDOW_SEC:
                _request_log.popleft()

            tokens_in_window = sum(t for _, t in _request_log)
            requests_in_window = len(_request_log)

            rpm_ok = requests_in_window < _RPM_LIMIT
            tpm_ok = tokens_in_window + tokens_needed <= _TPM_LIMIT

            if rpm_ok and tpm_ok:
                # Reserve the slot before releasing the lock.
                _request_log.append((now, tokens_needed))
                return

            # Compute how long until the oldest request ages out.
            oldest_ts = _request_log[0][0] if _request_log else now
            sleep_for = max(0.5, _WINDOW_SEC - (now - oldest_ts) + 0.5)

        log.info(
            "rate-limit wait: %.1fs (req_in_window=%d/%d tokens=%d/%d need=%d)",
            sleep_for, requests_in_window, _RPM_LIMIT,
            tokens_in_window, _TPM_LIMIT, tokens_needed,
        )
        time.sleep(sleep_for)


def _embed_call(texts: list[str], input_type: str) -> list[list[float]]:
    settings = get_settings()
    client = _get_client()
    res = client.embed(texts, model=settings.voyage_embed_model, input_type=input_type)
    return res.embeddings  # type: ignore[no-any-return]


@retry(
    stop=stop_after_attempt(5),
    wait=wait_exponential(multiplier=2, min=5, max=60),
    retry=retry_if_exception_type(voyageai.error.RateLimitError),
    reraise=True,
)
def _embed_with_backoff(texts: list[str], input_type: str) -> list[list[float]]:
    tokens = _estimate_tokens(texts)
    _wait_for_capacity(tokens)
    try:
        return _embed_call(texts, input_type)
    except voyageai.error.RateLimitError:
        # Voyage rejected even though our local accounting said OK — wait a
        # full window before tenacity retries.
        log.warning("Voyage 429 despite throttle; sleeping full %.0fs window", _WINDOW_SEC)
        time.sleep(_WINDOW_SEC)
        raise


def embed_batch(texts: list[str], input_type: str = "document") -> list[list[float]]:
    """Embed a batch of texts, auto-splitting to respect TPM limits.

    input_type: "document" when indexing, "query" when searching. Voyage uses
    different prompts internally for asymmetric retrieval.
    """
    if not texts:
        return []

    # Split into sub-batches that each fit under _MAX_BATCH_TOKENS.
    out: list[list[float]] = []
    sub: list[str] = []
    sub_tokens = 0
    for t in texts:
        t_tokens = max(1, int(len(t) / _CHARS_PER_TOKEN))
        if sub and sub_tokens + t_tokens > _MAX_BATCH_TOKENS:
            out.extend(_embed_with_backoff(sub, input_type))
            sub, sub_tokens = [], 0
        sub.append(t)
        sub_tokens += t_tokens
    if sub:
        out.extend(_embed_with_backoff(sub, input_type))
    return out


def embed_one(text: str, input_type: str = "query") -> list[float]:
    return embed_batch([text], input_type=input_type)[0]
