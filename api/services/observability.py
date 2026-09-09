"""Langfuse observability facade.

Spec: agent_prompts.md §6 invariant 4 — "All transitions logged to LangFuse
with latency + token cost." §6.4 — timeouts surface as span metadata so the
Debates tab + LangFuse dashboards can distinguish degraded runs.

Design:
  - Single Langfuse client, lazy. If `LANGFUSE_PUBLIC_KEY` is empty we return
    a no-op shim so every call site works in dev without credentials.
  - Two context managers: `span()` for orchestration steps (langgraph nodes,
    services), `generation()` for LLM calls (records model, latency, usage).
  - Both accept `level="ERROR"` or `level="WARNING"` to tint failed spans —
    used by the §6.4 hard-timeout fallbacks.
  - Synchronous (Langfuse SDK queues internally and flushes on exit).

Why our own facade and not `@observe`: agents/* and graph/* run in worker
threads under our timeout helper, and the decorator's OTel context can't
follow that hop cleanly. Explicit context managers give us deterministic
parent/child links via `parent_span_id`.
"""

from __future__ import annotations

import logging
import time
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

from ..config import settings

log = logging.getLogger(__name__)

_client = None
_init_attempted = False


def _get_client():
    """Return the Langfuse client or None if unconfigured / unavailable."""
    global _client, _init_attempted
    if _init_attempted:
        return _client
    _init_attempted = True
    if not (settings.langfuse_public_key and settings.langfuse_secret_key):
        log.info("langfuse: keys not set; observability disabled (no-op spans)")
        return None
    try:
        from langfuse import Langfuse
    except ImportError:
        log.warning("langfuse: package not installed; observability disabled")
        return None
    try:
        _client = Langfuse(
            public_key=settings.langfuse_public_key,
            secret_key=settings.langfuse_secret_key,
            host=settings.langfuse_host,
        )
        log.info("langfuse: client initialised host=%s", settings.langfuse_host)
    except Exception as exc:  # noqa: BLE001
        log.warning("langfuse: init failed: %s", exc)
        _client = None
    return _client


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------


class _SpanHandle:
    """Minimal handle exposed inside a span context.

    Wraps the live Langfuse span (or None in no-op mode). Call sites use
    `span.update(...)` to attach metadata that's only known mid-execution
    (e.g. token counts, fallback reasons).
    """

    def __init__(self, inner: Any | None, started: float) -> None:
        self._inner = inner
        self._started = started
        self.metadata: dict[str, Any] = {}
        self.output: Any = None
        self.level: str | None = None
        self.status_message: str | None = None

    def update(
        self,
        *,
        metadata: dict[str, Any] | None = None,
        output: Any = None,
        level: str | None = None,
        status_message: str | None = None,
    ) -> None:
        if metadata:
            self.metadata.update(metadata)
        if output is not None:
            self.output = output
        if level is not None:
            self.level = level
        if status_message is not None:
            self.status_message = status_message


@contextmanager
def span(
    name: str,
    *,
    input: Any = None,
    metadata: dict[str, Any] | None = None,
    trace_id: str | None = None,
    user_id: str | None = None,
) -> Iterator[_SpanHandle]:
    """Generic span. Use for langgraph nodes, services, scheduler ticks.

    `input` / `metadata` go on the start; further updates land on `.update()`
    inside the block.
    """
    client = _get_client()
    started = time.monotonic()
    inner = None
    if client is not None:
        try:
            inner = client.start_observation(
                name=name,
                as_type="span",
                input=input,
                metadata=metadata or {},
            )
            if user_id is not None and hasattr(inner, "update_trace"):
                inner.update_trace(user_id=user_id)
        except Exception as exc:  # noqa: BLE001
            log.debug("langfuse: start_observation(span) failed: %s", exc)
            inner = None

    handle = _SpanHandle(inner, started)
    try:
        yield handle
    except Exception as exc:
        handle.level = "ERROR"
        handle.status_message = f"{type(exc).__name__}: {exc}"
        handle.metadata["raised"] = True
        raise
    finally:
        handle.metadata["latency_ms"] = round((time.monotonic() - started) * 1000.0, 1)
        if inner is not None:
            try:
                inner.update(
                    output=handle.output,
                    metadata=handle.metadata,
                    level=handle.level,
                    status_message=handle.status_message,
                )
                inner.end()
            except Exception as exc:  # noqa: BLE001
                log.debug("langfuse: span.end failed: %s", exc)


@contextmanager
def generation(
    name: str, *, model: str, input: Any = None, metadata: dict[str, Any] | None = None
) -> Iterator[_SpanHandle]:
    """LLM-call span. Records model, latency, and (when call site sets
    `.update(metadata={"usage": {...}})`) token usage.
    """
    client = _get_client()
    started = time.monotonic()
    inner = None
    if client is not None:
        try:
            inner = client.start_observation(
                name=name,
                as_type="generation",
                model=model,
                input=input,
                metadata=metadata or {},
            )
        except Exception as exc:  # noqa: BLE001
            log.debug("langfuse: start_observation(generation) failed: %s", exc)
            inner = None

    handle = _SpanHandle(inner, started)
    try:
        yield handle
    except Exception as exc:
        handle.level = "ERROR"
        handle.status_message = f"{type(exc).__name__}: {exc}"
        handle.metadata["raised"] = True
        raise
    finally:
        handle.metadata["latency_ms"] = round((time.monotonic() - started) * 1000.0, 1)
        if inner is not None:
            try:
                usage = handle.metadata.pop("usage", None)
                inner.update(
                    output=handle.output,
                    metadata=handle.metadata,
                    usage_details=usage,
                    level=handle.level,
                    status_message=handle.status_message,
                )
                inner.end()
            except Exception as exc:  # noqa: BLE001
                log.debug("langfuse: generation.end failed: %s", exc)


def flush() -> None:
    """Flush queued events. Call at process shutdown / scheduler tick end."""
    client = _get_client()
    if client is None:
        return
    try:
        client.flush()
    except Exception as exc:  # noqa: BLE001
        log.debug("langfuse: flush failed: %s", exc)


def is_enabled() -> bool:
    return _get_client() is not None


__all__ = ["span", "generation", "flush", "is_enabled"]
