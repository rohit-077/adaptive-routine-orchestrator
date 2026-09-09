"""Shared retry policy for LLM calls across all agents.

`tenacity` was already a declared dependency but never actually used
anywhere in api/ — a single transient provider error (timeout, rate limit,
momentary 5xx) killed the whole negotiation node. `llm_retry` retries only
on failures that have a real chance of succeeding on a second attempt:
network/provider hiccups and malformed structured output. It does NOT retry
auth or bad-request style errors, which fail identically every time and
would just burn latency (and, for paid providers, partial quota) for
nothing.
"""

from __future__ import annotations

import json

from tenacity import retry, retry_if_exception, stop_after_attempt, wait_exponential

# Exception class names that mean "this will never succeed on retry" —
# matched by name rather than imported type so this doesn't need every
# provider SDK (openai / groq / google-genai) installed to work, and covers
# all three ecosystems' consistent naming for these cases.
_NON_RETRYABLE_NAMES = {
    "AuthenticationError", "PermissionDeniedError", "BadRequestError",
    "NotFoundError", "UnprocessableEntityError",
    "InvalidArgument", "PermissionDenied", "Unauthenticated",
}


def _is_transient(exc: BaseException) -> bool:
    if isinstance(exc, json.JSONDecodeError):
        return True  # malformed structured output — often a one-off glitch
    if type(exc).__name__ in _NON_RETRYABLE_NAMES:
        return False
    # Our own "backend not configured" / programming-error signals — retrying
    # a missing API key or bad call site will never succeed.
    if isinstance(exc, (RuntimeError, ValueError, KeyError, TypeError)):
        return False
    return True


llm_retry = retry(
    retry=retry_if_exception(_is_transient),
    stop=stop_after_attempt(3),
    wait=wait_exponential(multiplier=1, min=1, max=8),
    reraise=True,
)

__all__ = ["llm_retry"]
