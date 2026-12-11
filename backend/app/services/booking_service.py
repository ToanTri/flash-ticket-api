from fastapi import HTTPException, status
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession
from app.models.ticket import Booking, Event
from app.schemas.ticket import BookingCreate


async def process_atomic_booking(db: AsyncSession, payload: BookingCreate) -> Booking:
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


async def get_all_bookings(db: AsyncSession) -> list[Booking]:
    result = await db.execute(select(Booking).order_by(Booking.id.desc()))
    return list(result.scalars().all())
