import pytest
from app.core.config import settings
from app.core.redis import (
    _memory_cache,
    _memory_idempotency,
    _memory_rate,
    _memory_stock,
    _memory_stream,
)


@pytest.fixture(autouse=True)
def use_in_memory_redis(monkeypatch):
    monkeypatch.setattr(settings, "REDIS_URL", "memory://")
    _memory_cache.clear()
    _memory_rate.clear()
    _memory_idempotency.clear()
    _memory_stock.clear()
    _memory_stream.clear()
    yield
    _memory_cache.clear()
    _memory_rate.clear()
    _memory_idempotency.clear()
    _memory_stock.clear()
    _memory_stream.clear()
