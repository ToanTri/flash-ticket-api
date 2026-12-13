from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import select
from app.api import auth, bookings, events
from app.core.config import settings
from app.core.database import AsyncSessionLocal, Base, engine
from app.core.security import hash_password
from app.models.ticket import Event
from app.models.user import User


@asynccontextmanager
async def lifespan(app: FastAPI):
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    async with AsyncSessionLocal() as session:
        result = await session.execute(select(Event))
        if not result.scalars().first():
            session.add(Event(title="Vietnam Tech Summit 2026 - VIP Flash Sale", total_tickets=10, available_tickets=10, price=500000))
        admin_res = await session.execute(select(User).where(User.email == "admin@flashticket.vn"))
        if not admin_res.scalars().first():
            session.add(User(email="admin@flashticket.vn", hashed_password=hash_password("Admin@123"), role="ADMIN"))
        await session.commit()
    yield


app = FastAPI(title=settings.PROJECT_NAME, version="1.0.0", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:3000", "http://127.0.0.1:3000"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth.router)
app.include_router(events.router)
app.include_router(bookings.router)


@app.get("/health", tags=["System"])
async def health_check():
    return {"status": "healthy"}
