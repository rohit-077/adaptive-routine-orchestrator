"""Shared slowapi Limiter instance.

Routers import `limiter` from here (not from `main`) so that decorating an
endpoint with `@limiter.limit(...)` doesn't create a circular import with
`main.py`, which mounts every router.
"""

from __future__ import annotations

from slowapi import Limiter
from slowapi.util import get_remote_address

from .config import settings

limiter = Limiter(key_func=get_remote_address, storage_uri=settings.redis_url)

__all__ = ["limiter"]
