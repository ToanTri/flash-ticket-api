from contextlib import asynccontextmanager
from fastapi import Depends, FastAPI, HTTPException, status
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.database import AsyncSessionLocal, Base, engine, get_db
from app.models.ticket import Booking, Event
from app.schemas.ticket import BookingCreate, BookingResponse, EventCreate, EventResponse


@asynccontextmanager
async def lifespan(app: FastAPI):
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    async with AsyncSessionLocal() as session:
        result = await session.execute(select(Event))
        if not result.scalars().first():
            sample_event = Event(
                title="Vietnam Tech Summit 2026 - VIP Flash Sale",
                total_tickets=10,
                available_tickets=10,
                price=500000,
            )
            session.add(sample_event)
            await session.commit()
    yield


app = FastAPI(title=settings.PROJECT_NAME, version="1.0.0", lifespan=lifespan)


@app.get("/health", tags=["System"])
async def health_check():
    return {"status": "healthy"}


@app.get("/api/v1/events", response_model=list[EventResponse], tags=["Events"])
async def list_events(db: AsyncSession = Depends(get_db)):
    result = await db.execute(select(Event))
    return result.scalars().all()


@app.post("/api/v1/events", response_model=EventResponse, status_code=status.HTTP_201_CREATED, tags=["Events"])
async def create_event(payload: EventCreate, db: AsyncSession = Depends(get_db)):
    event = Event(
        title=payload.title,
        total_tickets=payload.total_tickets,
        available_tickets=payload.total_tickets,
        price=payload.price,
    )
    db.add(event)
    await db.commit()
    await db.refresh(event)
    return event


@app.post("/api/v1/bookings", response_model=BookingResponse, status_code=status.HTTP_201_CREATED, tags=["Bookings"])
async def book_ticket(payload: BookingCreate, db: AsyncSession = Depends(get_db)):
    stmt = (
        update(Event)
        .where(Event.id == payload.event_id, Event.available_tickets >= payload.quantity)
        .values(
            available_tickets=Event.available_tickets - payload.quantity,
            version=Event.version + 1,
        )
    )
    result = await db.execute(stmt)
    if result.rowcount == 0:
        await db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Tickets sold out or event does not exist",
        )

    booking = Booking(
        event_id=payload.event_id,
        user_email=payload.user_email,
        quantity=payload.quantity,
    )
    db.add(booking)
    await db.commit()
    await db.refresh(booking)
    return booking


@app.get("/api/v1/bookings", response_model=list[BookingResponse], tags=["Bookings"])
async def list_bookings(db: AsyncSession = Depends(get_db)):
    result = await db.execute(select(Booking).order_by(Booking.id.desc()))
    return result.scalars().all()
