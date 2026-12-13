import pytest
from httpx import ASGITransport, AsyncClient
from app.core.database import AsyncSessionLocal, Base, engine
from app.core.security import create_access_token, hash_password
from app.main import app
from app.models.user import User


@pytest.mark.asyncio
async def test_auth_rbac_and_booking_isolation():
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
        await conn.run_sync(Base.metadata.create_all)

    async with AsyncSessionLocal() as session:
        admin = User(
            email="admin@flashticket.vn",
            hashed_password=hash_password("Admin@123"),
            role="ADMIN",
        )
        session.add(admin)
        await session.commit()
        await session.refresh(admin)
        admin_headers = {"Authorization": f"Bearer {create_access_token(admin.id, admin.role)}"}

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        # 1. Register two customers
        res_a = await client.post(
            "/api/v1/auth/register",
            json={"email": "alice@example.com", "password": "Password123"},
        )
        assert res_a.status_code == 201

        res_b = await client.post(
            "/api/v1/auth/register",
            json={"email": "bob@example.com", "password": "Password123"},
        )
        assert res_b.status_code == 201

        # 2. Login as Alice
        login_a = await client.post(
            "/api/v1/auth/login",
            data={"username": "alice@example.com", "password": "Password123"},
        )
        assert login_a.status_code == 200
        alice_headers = {"Authorization": f"Bearer {login_a.json()['access_token']}"}

        # 3. Customer cannot create event (403 Forbidden)
        forbidden_res = await client.post(
            "/api/v1/events",
            json={"title": "Unauthorized Event", "total_tickets": 10, "price": 50000},
            headers=alice_headers,
        )
        assert forbidden_res.status_code == 403

        # 4. Admin creates event (201 Created)
        event_res = await client.post(
            "/api/v1/events",
            json={"title": "VIP Gala 2026", "total_tickets": 10, "price": 200000},
            headers=admin_headers,
        )
        assert event_res.status_code == 201
        event_id = event_res.json()["id"]

        # 5. Alice & Bob each book 1 ticket
        book_a = await client.post(
            "/api/v1/bookings",
            json={"event_id": event_id, "quantity": 1},
            headers=alice_headers,
        )
        assert book_a.status_code == 201
        assert book_a.json()["user_email"] == "alice@example.com"

        login_b = await client.post(
            "/api/v1/auth/login",
            data={"username": "bob@example.com", "password": "Password123"},
        )
        bob_headers = {"Authorization": f"Bearer {login_b.json()['access_token']}"}
        book_b = await client.post(
            "/api/v1/bookings",
            json={"event_id": event_id, "quantity": 1},
            headers=bob_headers,
        )
        assert book_b.status_code == 201

        # 6. Alice only sees her own booking (1), Admin sees all bookings (2)
        alice_list = await client.get("/api/v1/bookings", headers=alice_headers)
        assert len(alice_list.json()) == 1

        admin_list = await client.get("/api/v1/bookings", headers=admin_headers)
        assert len(admin_list.json()) == 2
