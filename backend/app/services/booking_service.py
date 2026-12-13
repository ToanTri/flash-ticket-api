from fastapi import HTTPException, status
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession
from app.core.redis import invalidate_events_cache
from app.models.ticket import Booking, Event
from app.models.user import User
from app.schemas.ticket import BookingCreate


async def process_atomic_booking(
    db: AsyncSession, payload: BookingCreate, current_user: User
) -> Booking:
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
        user_id=current_user.id,
        user_email=current_user.email,
        quantity=payload.quantity,
    )
    db.add(booking)
    await db.commit()
    await db.refresh(booking)
    await invalidate_events_cache()
    return booking


async def get_bookings_for_user(db: AsyncSession, current_user: User) -> list[Booking]:
    query = select(Booking).order_by(Booking.id.desc())
    if current_user.role != "ADMIN":
        query = query.where(Booking.user_id == current_user.id)
    result = await db.execute(query)
    return list(result.scalars().all())
