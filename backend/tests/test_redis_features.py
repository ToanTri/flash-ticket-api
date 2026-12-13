import pytest
from httpx import ASGITransport, AsyncClient
from app.core.database import AsyncSessionLocal, Base, engine
from app.core.redis import get_cached_events
from app.core.security import create_access_token, hash_password
from app.main import app
from app.models.user import User


@pytest.mark.asyncio
async def test_redis_cache_invalidation_and_rate_limiting():
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
        await conn.run_sync(Base.metadata.create_all)

    async with AsyncSessionLocal() as session:
        admin = User(email="admin@redis.vn", hashed_password=hash_password("Admin@123"), role="ADMIN")
        spammer = User(email="bot@redis.vn", hashed_password=hash_password("Bot@1234"), role="CUSTOMER")
        session.add_all([admin, spammer])
        await session.commit()
        await session.refresh(admin)
        await session.refresh(spammer)

        admin_headers = {"Authorization": f"Bearer {create_access_token(admin.id, admin.role)}"}
        bot_headers = {"Authorization": f"Bearer {create_access_token(spammer.id, spammer.role)}"}

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        # 1. Create event & populate cache on GET
        ev = await client.post(
            "/api/v1/events",
            json={"title": "Redis Cache Show", "total_tickets": 20, "price": 150000},
            headers=admin_headers,
        )
        assert ev.status_code == 201
        event_id = ev.json()["id"]

        assert await get_cached_events() is None
        list_res = await client.get("/api/v1/events")
        assert list_res.status_code == 200
        assert await get_cached_events() is not None

        # 2. Spammer sends 7 rapid booking requests -> first 5 pass (201), 6th & 7th hit 429
        statuses = []
        for _ in range(7):
            res = await client.post(
                "/api/v1/bookings",
                json={"event_id": event_id, "quantity": 1},
                headers=bot_headers,
            )
            statuses.append(res.status_code)

        assert statuses[:5] == [201, 201, 201, 201, 201]
        assert statuses[5:] == [429, 429]

        # 3. Cache was invalidated after booking, next GET reflects updated 15 tickets
        assert await get_cached_events() is None
        updated_events = (await client.get("/api/v1/events")).json()
        target = next(e for e in updated_events if e["id"] == event_id)
        assert target["available_tickets"] == 15
