import asyncio
import pytest
from httpx import ASGITransport, AsyncClient
from app.core.database import AsyncSessionLocal, Base, engine
from app.core.security import create_access_token, hash_password
from app.main import app
from app.models.user import User


@pytest.mark.asyncio
async def test_high_concurrency_booking_prevents_overselling():
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
        await conn.run_sync(Base.metadata.create_all)

    pwd_hash = hash_password("Pass@123")
    async with AsyncSessionLocal() as session:
        admin = User(email="admin@test.com", hashed_password=pwd_hash, role="ADMIN")
        customers = [
            User(email=f"user{i}@example.com", hashed_password=pwd_hash, role="CUSTOMER")
            for i in range(30)
        ]
        session.add(admin)
        session.add_all(customers)
        await session.commit()
        await session.refresh(admin)
        for u in customers:
            await session.refresh(u)

        admin_headers = {"Authorization": f"Bearer {create_access_token(admin.id, admin.role)}"}
        customer_headers = [
            {"Authorization": f"Bearer {create_access_token(u.id, u.role)}"}
            for u in customers
        ]

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        event_res = await client.post(
            "/api/v1/events",
            json={"title": "Concurrency Stress Test Concert", "total_tickets": 5, "price": 100000},
            headers=admin_headers,
        )
        assert event_res.status_code == 201
        event_id = event_res.json()["id"]

        tasks = [
            client.post(
                "/api/v1/bookings",
                json={"event_id": event_id, "quantity": 1},
                headers=headers,
            )
            for headers in customer_headers
        ]
        responses = await asyncio.gather(*tasks)

        success_count = sum(1 for r in responses if r.status_code == 201)
        conflict_count = sum(1 for r in responses if r.status_code == 409)

        assert success_count == 5
        assert conflict_count == 25

        events = (await client.get("/api/v1/events")).json()
        target_event = next(e for e in events if e["id"] == event_id)
        assert target_event["available_tickets"] == 0
