import logging
from typing import Any

import redis
import redis.asyncio as aioredis

from app.core.config import settings

logger = logging.getLogger(__name__)

_sync_client: redis.Redis | None = None
_async_client: aioredis.Redis | None = None


def get_redis() -> redis.Redis | None:
    global _sync_client
    try:
        if _sync_client is None:
            _sync_client = redis.from_url(
                settings.redis_url,
                decode_responses=True,
                socket_connect_timeout=2,
                socket_timeout=2,
            )
        _sync_client.ping()
        return _sync_client
    except Exception as exc:
        logger.warning("Redis unavailable (falling back to PostgreSQL): %s", exc)
        return None


def get_async_redis() -> aioredis.Redis:
    global _async_client
    if _async_client is None:
        _async_client = aioredis.from_url(
            settings.redis_url,
            decode_responses=True,
            socket_connect_timeout=2,
        )
    return _async_client


def cache_get(key: str) -> str | None:
    client = get_redis()
    if not client:
        return None
    try:
        return client.get(key)
    except Exception:
        return None


def cache_set(key: str, value: str, ttl_seconds: int = 30) -> None:
    client = get_redis()
    if not client:
        return
    try:
        client.set(key, value, ex=ttl_seconds)
    except Exception:
        pass


def cache_delete(key: str) -> None:
    client = get_redis()
    if not client:
        return
    try:
        client.delete(key)
    except Exception:
        pass


def publish_event(channel: str, payload: dict[str, Any]) -> bool:
    import json

    client = get_redis()
    if not client:
        return False
    try:
        client.publish(channel, json.dumps(payload, default=str))
        return True
    except Exception as exc:
        logger.warning("Failed to publish Redis event to %s: %s", channel, exc)
        return False
