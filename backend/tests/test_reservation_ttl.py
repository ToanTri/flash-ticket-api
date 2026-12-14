import asyncio
import pytest
from httpx import ASGITransport, AsyncClient
from app.main import app


@pytest.mark.asyncio
async def test_reservation_confirm_and_auto_expire_release():
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        # Register & login admin-like or customer user
        await client.post("/api/v1/auth/register", json={"email": "ttl_user@example.com", "password": "Password@123"})
        login_res = await client.post("/api/v1/auth/login", data={"username": "ttl_user@example.com", "password": "Password@123"})
        token = login_res.json()["access_token"]
        headers = {"Authorization": f"Bearer {token}"}

        # Ensure an event exists
        events = (await client.get("/api/v1/events")).json()
        if not events:
            from app.core.database import AsyncSessionLocal
            from app.models.ticket import Event
            async with AsyncSessionLocal() as s:
                s.add(Event(title="TTL Test Concert", total_tickets=5, available_tickets=5, price=100000))
                await s.commit()
            events = (await client.get("/api/v1/events")).json()

        ev = events[0]
        initial_avail = ev["available_tickets"]

        # 1. Book with 1s TTL and let it expire
        b1 = await client.post("/api/v1/bookings", json={"event_id": ev["id"], "quantity": 1, "hold_seconds": 1}, headers=headers)
        assert b1.status_code == 201
        b1_data = b1.json()
        assert b1_data["status"] == "PENDING_PAYMENT"

        await asyncio.sleep(1.2)
        rel = await client.post("/api/v1/bookings/release-expired")
        assert rel.status_code == 200
        assert rel.json()["released_bookings"] >= 1

        # Confirming expired booking must fail with 409
        late_confirm = await client.post(f"/api/v1/bookings/{b1_data['id']}/confirm", headers=headers)
        assert late_confirm.status_code == 409

        # Stock must be restored
        after_release = [e for e in (await client.get("/api/v1/events")).json() if e["id"] == ev["id"]][0]
        assert after_release["available_tickets"] == initial_avail

        # 2. Book with 60s TTL and confirm immediately
        b2 = await client.post("/api/v1/bookings", json={"event_id": ev["id"], "quantity": 1, "hold_seconds": 60}, headers=headers)
        assert b2.status_code == 201
        conf = await client.post(f"/api/v1/bookings/{b2.json()['id']}/confirm", headers=headers)
        assert conf.status_code == 200
        assert conf.json()["status"] == "CONFIRMED"
