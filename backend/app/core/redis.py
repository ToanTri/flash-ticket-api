import hashlib
import json
import time
from fastapi import HTTPException, status
from redis.asyncio import Redis, from_url
from redis.exceptions import RedisError
from app.core.config import settings

_redis_client: Redis | None = None
_memory_cache: dict[str, tuple[str, float]] = {}
_memory_rate: dict[str, list[float]] = {}
_memory_idempotency: dict[str, tuple[str, float]] = {}
_memory_stock: dict[str, int] = {}
_memory_stream: list[tuple[str, dict[str, str]]] = []

LUA_DECR_STOCK = """
local stock = redis.call('GET', KEYS[1])
if not stock then
    return -2
end
if tonumber(stock) < tonumber(ARGV[1]) then
    return -1
end
return redis.call('DECRBY', KEYS[1], ARGV[1])
"""


def get_redis() -> Redis | None:
    global _redis_client
    if settings.REDIS_URL.startswith("memory://"):
        return None
    if _redis_client is None:
        _redis_client = from_url(settings.REDIS_URL, decode_responses=True)
    return _redis_client


def compute_payload_hash(payload_dict: dict) -> str:
    canonical = json.dumps(payload_dict, sort_keys=True)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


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


async def sync_event_stock_cache(event_id: int, available_tickets: int, overwrite: bool = True) -> None:
    key = f"event:{event_id}:stock"
    client = get_redis()
    if client is None:
        if overwrite or key not in _memory_stock:
            _memory_stock[key] = available_tickets
        return
    try:
        if overwrite:
            await client.set(key, available_tickets)
        else:
            await client.set(key, available_tickets, nx=True)
    except (RedisError, OSError):
        pass


async def reserve_stock_via_lua(event_id: int, quantity: int) -> int:
    """Returns remaining stock >= 0, -1 if sold out, -2 if stock key not initialized."""
    key = f"event:{event_id}:stock"
    client = get_redis()
    if client is None:
        if key not in _memory_stock:
            return -2
        if _memory_stock[key] < quantity:
            return -1
        _memory_stock[key] -= quantity
        return _memory_stock[key]
    try:
        res = await client.eval(LUA_DECR_STOCK, 1, key, quantity)
        return int(res)
    except (RedisError, OSError):
        return -2


async def push_booking_stream(entry: dict[str, str]) -> str:
    stream_key = "bookings:stream"
    client = get_redis()
    if client is None:
        msg_id = f"{int(time.time() * 1000)}-{len(_memory_stream) + 1}"
        _memory_stream.append((msg_id, entry))
        return msg_id
    try:
        return await client.xadd(stream_key, entry)
    except (RedisError, OSError):
        msg_id = f"{int(time.time() * 1000)}-{len(_memory_stream) + 1}"
        _memory_stream.append((msg_id, entry))
        return msg_id


async def pop_booking_stream_batch(count: int = 50) -> list[tuple[str, dict[str, str]]]:
    stream_key = "bookings:stream"
    client = get_redis()
    if client is None:
        batch = _memory_stream[:count]
        del _memory_stream[:count]
        return batch
    try:
        entries = await client.xrange(stream_key, count=count)
        if entries:
            msg_ids = [item[0] for item in entries]
            await client.xdel(stream_key, *msg_ids)
        return entries
    except (RedisError, OSError):
        return []


async def acquire_idempotency_lock(
    user_id: int, idem_key: str, payload_hash: str, ttl: int = 86400
) -> dict | None:
    """Returns cached response dict if already completed, None if lock acquired."""
    key = f"idempotency:user:{user_id}:{idem_key}"
    initial_val = json.dumps({"state": "PROCESSING", "payload_hash": payload_hash})
    client = get_redis()

    if client is None:
        now = time.monotonic()
        existing = _memory_idempotency.get(key)
        if existing and existing[1] > now:
            record = json.loads(existing[0])
            if record["payload_hash"] != payload_hash:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="Idempotency-Key already used with different request payload",
                )
            if record["state"] == "PROCESSING":
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="Request with this Idempotency-Key is currently in progress",
                )
            return record["response"]
        _memory_idempotency[key] = (initial_val, now + ttl)
        return None

    try:
        acquired = await client.set(key, initial_val, nx=True, ex=ttl)
        if acquired:
            return None
        raw = await client.get(key)
        if not raw:
            return None
        record = json.loads(raw)
        if record["payload_hash"] != payload_hash:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Idempotency-Key already used with different request payload",
            )
        if record["state"] == "PROCESSING":
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Request with this Idempotency-Key is currently in progress",
            )
        return record["response"]
    except HTTPException:
        raise
    except (RedisError, OSError):
        return None


async def save_idempotency_response(
    user_id: int, idem_key: str, payload_hash: str, response_data: dict, ttl: int = 86400
) -> None:
    key = f"idempotency:user:{user_id}:{idem_key}"
    stored = json.dumps({"state": "COMPLETED", "payload_hash": payload_hash, "response": response_data})
    client = get_redis()
    if client is None:
        _memory_idempotency[key] = (stored, time.monotonic() + ttl)
        return
    try:
        await client.setex(key, ttl, stored)
    except (RedisError, OSError):
        pass


async def release_idempotency_lock(user_id: int, idem_key: str) -> None:
    key = f"idempotency:user:{user_id}:{idem_key}"
    client = get_redis()
    if client is None:
        _memory_idempotency.pop(key, None)
        return
    try:
        await client.delete(key)
    except (RedisError, OSError):
        pass


async def set_reservation_ttl(booking_id: int, ttl_seconds: int) -> None:
    key = f"reservation:booking:{booking_id}"
    client = get_redis()
    if client is None:
        _memory_cache[key] = ("PENDING_PAYMENT", time.monotonic() + ttl_seconds)
        return
    try:
        await client.setex(key, ttl_seconds, "PENDING_PAYMENT")
    except (RedisError, OSError):
        pass


async def delete_reservation_ttl(booking_id: int) -> None:
    key = f"reservation:booking:{booking_id}"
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
