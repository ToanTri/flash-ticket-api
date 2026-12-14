import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.api.ai import get_session
from app.api.ops import get_ops_session
from app.core.database import Base
from app.main import app
from app.models.ticket import Event
from scripts.train_bot import train_and_save_model


@pytest.mark.asyncio
async def test_local_ai_rag_quotation_and_ops_workflow():
    metrics = train_and_save_model()
    assert metrics["cv_accuracy"] >= 0.70
    assert metrics["knowledge_chunks_count"] >= 4

    test_engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with test_engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    TestSession = async_sessionmaker(test_engine, class_=AsyncSession, expire_on_commit=False)

    async with TestSession() as seed_db:
        seed_db.add(Event(title="Vietnam Tech Summit 2026", total_tickets=100, available_tickets=100, price=1000000))
        await seed_db.commit()

    async def override_session():
        async with TestSession() as session:
            yield session

    app.dependency_overrides[get_session] = override_session
    app.dependency_overrides[get_ops_session] = override_session
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            r_quote = await client.post("/api/v1/ai/chat", json={"message": "Báo giá giúp tôi 10 vé sự kiện Tech Summit xuất hóa đơn VAT"})
            assert r_quote.status_code == 200
            assert "X-Request-ID" in r_quote.headers
            data_q = r_quote.json()
            assert data_q["intent"] == "auto_quote"
            assert data_q["quote"]["total_amount"] == 9720000.0

            r_wh = await client.get("/api/v1/ops/webhooks/deliveries")
            assert r_wh.status_code == 200
            assert r_wh.json()[0]["event"] == "quote.generated"

            r_rag = await client.post("/api/v1/ai/chat", json={"message": "Chính sách hoàn hủy vé trước sự kiện như thế nào?"})
            assert r_rag.status_code == 200
            assert r_rag.json()["intent"] == "refund_policy"

            r_unk = await client.post("/api/v1/ai/chat", json={"message": "xyzqwerty12345 không rõ nghĩa"})
            assert r_unk.status_code == 200
            assert r_unk.json()["logged_for_review"] is True

            r_ops = await client.get("/api/v1/ops/metrics")
            assert r_ops.status_code == 200
            assert r_ops.json()["dependencies"]["postgresql"]["status"] == "healthy"
    finally:
        app.dependency_overrides.clear()
        await test_engine.dispose()
