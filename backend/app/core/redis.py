import json
import time
from fastapi import HTTPException, status
from redis.asyncio import Redis, from_url
from redis.exceptions import RedisError
from app.core.config import settings

_redis_client: Redis | None = None
_memory_cache: dict[str, tuple[str, float]] = {}
_memory_rate: dict[str, list[float]] = {}


def get_redis() -> Redis | None:
    global _redis_client
    if settings.REDIS_URL.startswith("memory://"):
        return None
    if _redis_client is None:
        _redis_client = from_url(settings.REDIS_URL, decode_responses=True)
    return _redis_client


async def get_cached_events() -> list[dict] | None:
    key = "events:all"
    client = get_redis()
    if client is None:
        item = _memory_cache.get(key)
        if item and item[1] > time.monotonic():
            return json.loads(item[0])
        _memory_cache.pop(key, None)
        return None
    try:
        raw = await client.get(key)
        return json.loads(raw) if raw else None
    except (RedisError, OSError):
        return None


async def set_cached_events(events: list[dict], ttl: int = 60) -> None:
    key = "events:all"
    serialized = json.dumps(events)
    client = get_redis()
    if client is None:
        _memory_cache[key] = (serialized, time.monotonic() + ttl)
        return
    try:
        await client.setex(key, ttl, serialized)
    except (RedisError, OSError):
        pass


async def invalidate_events_cache() -> None:
    key = "events:all"
    client = get_redis()
    if client is None:
        _memory_cache.pop(key, None)
        return
    try:
        await client.delete(key)
    except (RedisError, OSError):
        pass


async def enforce_booking_rate_limit(user_id: int, limit: int = 5, window_seconds: int = 10) -> None:
    key = f"ratelimit:booking:user:{user_id}"
    client = get_redis()
    if client is None:
        now = time.monotonic()
        timestamps = [t for t in _memory_rate.get(key, []) if now - t < window_seconds]
        if len(timestamps) >= limit:
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail="Too many booking requests. Please try again in a few seconds.",
                headers={"Retry-After": str(window_seconds)},
            )
        timestamps.append(now)
        _memory_rate[key] = timestamps
        return

    try:
        current = await client.incr(key)
        if current == 1:
            await client.expire(key, window_seconds)
        if current > limit:
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail="Too many booking requests. Please try again in a few seconds.",
                headers={"Retry-After": str(window_seconds)},
            )
    except HTTPException:
        raise
    except (RedisError, OSError):
        pass
