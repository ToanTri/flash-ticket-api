import asyncio
import pytest
from httpx import ASGITransport, AsyncClient
from app.core.database import Base, engine
from app.main import app


@pytest.mark.asyncio
async def test_high_concurrency_booking_prevents_overselling():
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
        await conn.run_sync(Base.metadata.create_all)

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        event_res = await client.post(
            "/api/v1/events",
            json={"title": "Concurrency Stress Test Concert", "total_tickets": 5, "price": 100000},
        )
        assert event_res.status_code == 201
        event_id = event_res.json()["id"]

        tasks = [
            client.post(
                "/api/v1/bookings",
                json={"event_id": event_id, "user_email": f"user{i}@example.com", "quantity": 1},
            )
            for i in range(30)
        ]
        responses = await asyncio.gather(*tasks)

        success_count = sum(1 for r in responses if r.status_code == 201)
        conflict_count = sum(1 for r in responses if r.status_code == 409)

        assert success_count == 5
        assert conflict_count == 25

        events = (await client.get("/api/v1/events")).json()
        target_event = next(e for e in events if e["id"] == event_id)
        assert target_event["available_tickets"] == 0
