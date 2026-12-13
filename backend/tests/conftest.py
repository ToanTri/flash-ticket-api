import pytest
from app.core.config import settings
from app.core.redis import _memory_cache, _memory_rate


@pytest.fixture(autouse=True)
def use_in_memory_redis(monkeypatch):
    monkeypatch.setattr(settings, "REDIS_URL", "memory://")
    _memory_cache.clear()
    _memory_rate.clear()
    yield
    _memory_cache.clear()
    _memory_rate.clear()
