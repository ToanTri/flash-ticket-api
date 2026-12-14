import uuid
import pytest
from httpx import ASGITransport, AsyncClient
from app.core.database import AsyncSessionLocal
from app.main import app
from app.models.ticket import Event


@pytest.mark.asyncio
async def test_idempotency_key_and_lua_stream_fast_track():
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        email = f"idem_{uuid.uuid4().hex[:6]}@example.com"
        await client.post("/api/v1/auth/register", json={"email": email, "password": "Password@123"})
        login_res = await client.post("/api/v1/auth/login", data={"username": email, "password": "Password@123"})
        headers = {"Authorization": f"Bearer {login_res.json()['access_token']}"}

        async with AsyncSessionLocal() as s:
            ev = Event(title="Lua & Idempotency Concert", total_tickets=3, available_tickets=3, price=200000)
            s.add(ev)
            await s.commit()
            await s.refresh(ev)
            ev_id = ev.id

        # 1. Idempotency-Key test: duplicate retry returns exact same booking without double-deducting stock
        idem_key = f"req-{uuid.uuid4()}"
        h_idem = {**headers, "Idempotency-Key": idem_key}
        r1 = await client.post("/api/v1/bookings", json={"event_id": ev_id, "quantity": 1}, headers=h_idem)
        r2 = await client.post("/api/v1/bookings", json={"event_id": ev_id, "quantity": 1}, headers=h_idem)
        assert r1.status_code == 201
        assert r2.status_code == 201
        assert r1.json()["id"] == r2.json()["id"]

        # Reusing same Idempotency-Key with different payload must return 409
        r_conflict = await client.post("/api/v1/bookings", json={"event_id": ev_id, "quantity": 2}, headers=h_idem)
        assert r_conflict.status_code == 409

        # Stock should only be decremented once (3 -> 2)
        ev_after_idem = [e for e in (await client.get("/api/v1/events")).json() if e["id"] == ev_id][0]
        assert ev_after_idem["available_tickets"] == 2

        # 2. Fast-track Lua Script + Redis Streams test (2 tickets left -> 2 succeed 202, 3rd rejected 409 on RAM)
        f1 = await client.post("/api/v1/bookings/fast-track", json={"event_id": ev_id, "quantity": 1}, headers=headers)
        f2 = await client.post("/api/v1/bookings/fast-track", json={"event_id": ev_id, "quantity": 1}, headers=headers)
        f3 = await client.post("/api/v1/bookings/fast-track", json={"event_id": ev_id, "quantity": 1}, headers=headers)
        assert f1.status_code == 202 and f1.json()["remaining_ram_stock"] == 1
        assert f2.status_code == 202 and f2.json()["remaining_ram_stock"] == 0
        assert f3.status_code == 409

        # Flush stream to PostgreSQL and verify final stock is 0
        flush_res = await client.post("/api/v1/bookings/flush-stream")
        assert flush_res.status_code == 200
        assert flush_res.json()["persisted_bookings"] == 2

        ev_final = [e for e in (await client.get("/api/v1/events")).json() if e["id"] == ev_id][0]
        assert ev_final["available_tickets"] == 0
