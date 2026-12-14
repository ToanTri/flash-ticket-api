import asyncio
from contextlib import asynccontextmanager, suppress
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import select, text
from app.api import ai, auth, bookings, events, ops
from app.core.config import settings
from app.core.database import AsyncSessionLocal, Base, engine
from app.core.observability import RequestTracingMiddleware
from app.core.redis import sync_event_stock_cache
from app.core.security import hash_password
from app.models.ai_log import BotUnansweredLog  # noqa: F401
from app.models.ticket import Event
from app.models.user import User
from app.services.ai_service import ensure_bot_model_loaded
from app.services.booking_service import flush_booking_stream, release_expired_bookings


async def _background_workers(stop_event: asyncio.Event) -> None:
    while not stop_event.is_set():
        with suppress(Exception):
            async with AsyncSessionLocal() as session:
                await flush_booking_stream(session, batch_size=100)
                await release_expired_bookings(session)
        with suppress(asyncio.TimeoutError):
            await asyncio.wait_for(stop_event.wait(), timeout=1.0)


@asynccontextmanager
async def lifespan(app: FastAPI):
    ensure_bot_model_loaded()
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    with suppress(Exception):
        async with engine.begin() as conn:
            await conn.execute(text("ALTER TABLE bookings ADD COLUMN IF NOT EXISTS expires_at TIMESTAMPTZ"))
    async with AsyncSessionLocal() as session:
        result = await session.execute(select(Event))
        events_list = result.scalars().all()
        if not events_list:
            default_ev = Event(title="Vietnam Tech Summit 2026 - VIP Flash Sale", total_tickets=10, available_tickets=10, price=500000)
            session.add(default_ev)
            await session.flush()
            events_list = [default_ev]
        admin_res = await session.execute(select(User).where(User.email == "admin@flashticket.vn"))
        if not admin_res.scalars().first():
            session.add(User(email="admin@flashticket.vn", hashed_password=hash_password("Admin@123"), role="ADMIN"))
        await session.commit()
        for ev in events_list:
            await sync_event_stock_cache(ev.id, ev.available_tickets, overwrite=True)

    stop_event = asyncio.Event()
    worker_task = asyncio.create_task(_background_workers(stop_event))
    try:
        yield
    finally:
        stop_event.set()
        await worker_task


app = FastAPI(title=settings.PROJECT_NAME, version="2.2.0", lifespan=lifespan)
app.add_middleware(RequestTracingMiddleware)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:3000", "http://127.0.0.1:3000"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["X-Request-ID", "X-Process-Time-Ms"],
)
app.include_router(auth.router)
app.include_router(events.router)
app.include_router(bookings.router)
app.include_router(ai.router)
app.include_router(ops.router)


@app.get("/health", tags=["System"])
async def health_check():
    return {"status": "healthy"}
