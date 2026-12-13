import asyncio
import time
import uuid
import httpx

BASE_URL = "http://localhost:8000"
TOTAL_USERS = 100
AVAILABLE_TICKETS = 20


async def run_load_test():
    async with httpx.AsyncClient(base_url=BASE_URL, timeout=30.0) as client:
        # 1. Login as Admin
        login_admin = await client.post(
            "/api/v1/auth/login",
            data={"username": "admin@flashticket.vn", "password": "Admin@123"},
        )
        login_admin.raise_for_status()
        admin_token = login_admin.json()["access_token"]
        admin_headers = {"Authorization": f"Bearer {admin_token}"}

        # 2. Create flash-sale event with 20 tickets
        run_tag = uuid.uuid4().hex[:6]
        ev_res = await client.post(
            "/api/v1/events",
            json={
                "title": f"Flash Sale Benchmark #{run_tag}",
                "total_tickets": AVAILABLE_TICKETS,
                "price": 299000,
            },
            headers=admin_headers,
        )
        ev_res.raise_for_status()
        event_id = ev_res.json()["id"]

        # 3. Register & login 100 distinct users
        user_headers = []
        for i in range(TOTAL_USERS):
            email = f"load_{run_tag}_{i}@example.com"
            pwd = "Password123!"
            await client.post("/api/v1/auth/register", json={"email": email, "password": pwd})
            tok = (await client.post("/api/v1/auth/login", data={"username": email, "password": pwd})).json()["access_token"]
            user_headers.append({"Authorization": f"Bearer {tok}"})

        # 4. Fire 100 simultaneous booking requests
        start = time.perf_counter()
        tasks = [
            client.post("/api/v1/bookings", json={"event_id": event_id, "quantity": 1}, headers=h)
            for h in user_headers
        ]
        responses = await asyncio.gather(*tasks)
        elapsed = time.perf_counter() - start

        # 5. Verify final inventory
        events = (await client.get("/api/v1/events")).json()
        final_event = next(e for e in events if e["id"] == event_id)

        s201 = sum(1 for r in responses if r.status_code == 201)
        s409 = sum(1 for r in responses if r.status_code == 409)
        s429 = sum(1 for r in responses if r.status_code == 429)

        print("\n=== FLASH-TICKET HIGH-CONCURRENCY BENCHMARK ===")
        print(f"Concurrent Requests : {TOTAL_USERS}")
        print(f"Initial Tickets     : {AVAILABLE_TICKETS}")
        print(f"201 Created (Won)   : {s201}")
        print(f"409 Conflict (Sold) : {s409}")
        print(f"429 Rate Limited    : {s429}")
        print(f"Remaining Tickets   : {final_event['available_tickets']}")
        print(f"Total Elapsed Time  : {elapsed:.3f}s ({TOTAL_USERS / elapsed:.1f} req/s)")
        print("===============================================\n")


if __name__ == "__main__":
    asyncio.run(run_load_test())
