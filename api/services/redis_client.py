"""Shared Redis client — lazy singleton.

Despite `redis>=5.2` being a declared dependency and REDIS_URL/
REDIS_KEY_PREFIX being configured, nothing in api/ actually connected to
Redis before this (services/memory.py is Pinecone-only, per its own
docstring). Used by: per-user plan-negotiation cost throttling
(routers/plans.py), JWT revocation on logout (routers/_deps.py,
routers/auth.py), and the nightly-job distributed lock
(services/scheduler.py).
"""

from __future__ import annotations

import redis

from ..config import settings

_client: redis.Redis | None = None


def get_redis() -> redis.Redis:
    global _client
    if _client is None:
        _client = redis.Redis.from_url(settings.redis_url, decode_responses=True)
    return _client


def key(*parts: str) -> str:
    return settings.redis_key_prefix + ":".join(parts)


__all__ = ["get_redis", "key"]
