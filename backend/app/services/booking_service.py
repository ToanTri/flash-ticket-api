from datetime import datetime, timedelta, timezone
from fastapi import HTTPException, status
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession
from app.core.redis import (
    delete_reservation_ttl,
    invalidate_events_cache,
    pop_booking_stream_batch,
    push_booking_stream,
    reserve_stock_via_lua,
    set_reservation_ttl,
    sync_event_stock_cache,
)
from app.models.ticket import Booking, Event
from app.models.user import User
from app.schemas.ticket import BookingCreate


def _as_utc(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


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

    now = datetime.now(timezone.utc)
    is_instant = payload.auto_confirm
    booking_status = "CONFIRMED" if is_instant else "PENDING_PAYMENT"
    expires_at = None if is_instant else now + timedelta(seconds=payload.hold_seconds)

    booking = Booking(
        event_id=payload.event_id,
        user_id=current_user.id,
        user_email=current_user.email,
        quantity=payload.quantity,
        status=booking_status,
        expires_at=expires_at,
    )
    db.add(booking)
    await db.commit()
    await db.refresh(booking)

    ev_res = await db.execute(select(Event.available_tickets).where(Event.id == payload.event_id))
    avail = ev_res.scalar_one_or_none()
    if avail is not None:
        await sync_event_stock_cache(payload.event_id, avail, overwrite=True)

    if not is_instant:
        await set_reservation_ttl(booking.id, payload.hold_seconds)
    await invalidate_events_cache()
    return booking


async def process_lua_stream_booking(
    db: AsyncSession, payload: BookingCreate, current_user: User
) -> dict:
    remaining = await reserve_stock_via_lua(payload.event_id, payload.quantity)
    if remaining == -2:
        ev_res = await db.execute(select(Event).where(Event.id == payload.event_id))
        event = ev_res.scalars().first()
        if not event:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Event not found")
        await sync_event_stock_cache(event.id, event.available_tickets, overwrite=False)
        remaining = await reserve_stock_via_lua(payload.event_id, payload.quantity)

    if remaining < 0:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Tickets sold out (blocked instantaneously at Redis Lua layer)",
        )

    stream_id = await push_booking_stream(
        {
            "event_id": str(payload.event_id),
            "user_id": str(current_user.id),
            "user_email": current_user.email,
            "quantity": str(payload.quantity),
            "hold_seconds": str(payload.hold_seconds),
        }
    )
    return {
        "stream_id": stream_id,
        "event_id": payload.event_id,
        "user_email": current_user.email,
        "quantity": payload.quantity,
        "status": "QUEUED",
        "remaining_ram_stock": remaining,
    }


async def flush_booking_stream(db: AsyncSession, batch_size: int = 50) -> int:
    entries = await pop_booking_stream_batch(count=batch_size)
    if not entries:
        return 0

    now = datetime.now(timezone.utc)
    created_bookings: list[tuple[Booking, int]] = []

    for _, data in entries:
        event_id = int(data["event_id"])
        user_id = int(data["user_id"])
        user_email = data["user_email"]
        quantity = int(data["quantity"])
        hold_seconds = int(data.get("hold_seconds", 300))

        upd = await db.execute(
            update(Event)
            .where(Event.id == event_id, Event.available_tickets >= quantity)
            .values(
                available_tickets=Event.available_tickets - quantity,
                version=Event.version + 1,
            )
        )
        if upd.rowcount == 1:
            b = Booking(
                event_id=event_id,
                user_id=user_id,
                user_email=user_email,
                quantity=quantity,
                status="PENDING_PAYMENT",
                expires_at=now + timedelta(seconds=hold_seconds),
            )
            db.add(b)
            created_bookings.append((b, hold_seconds))

    await db.commit()
    for b, hold_sec in created_bookings:
        await db.refresh(b)
        await set_reservation_ttl(b.id, hold_sec)
    if created_bookings:
        await invalidate_events_cache()
    return len(created_bookings)


async def confirm_booking_payment(
    db: AsyncSession, booking_id: int, current_user: User
) -> Booking:
    res = await db.execute(select(Booking).where(Booking.id == booking_id))
    booking = res.scalars().first()
    if not booking or (current_user.role != "ADMIN" and booking.user_id != current_user.id):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Booking not found")

    now = datetime.now(timezone.utc)
    exp = _as_utc(booking.expires_at)
    if booking.status != "PENDING_PAYMENT" or (exp is not None and exp <= now):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Cannot confirm booking in status {booking.status} or reservation expired",
        )

    stmt = (
        update(Booking)
        .where(Booking.id == booking_id, Booking.status == "PENDING_PAYMENT")
        .values(status="CONFIRMED", expires_at=None)
    )
    upd = await db.execute(stmt)
    if upd.rowcount == 0:
        await db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Booking already confirmed or expired",
        )

    await db.commit()
    await db.refresh(booking)
    await delete_reservation_ttl(booking.id)
    return booking


async def release_expired_bookings(db: AsyncSession) -> int:
    now = datetime.now(timezone.utc)
    res = await db.execute(
        select(Booking).where(
            Booking.status == "PENDING_PAYMENT",
            Booking.expires_at.is_not(None),
        )
    )
    candidates = res.scalars().all()
    released_count = 0

    for item in candidates:
        exp = _as_utc(item.expires_at)
        if exp is None or exp > now:
            continue

        lock_stmt = (
            update(Booking)
            .where(Booking.id == item.id, Booking.status == "PENDING_PAYMENT")
            .values(status="EXPIRED")
        )
        lock_res = await db.execute(lock_stmt)
        if lock_res.rowcount == 1:
            await db.execute(
                update(Event)
                .where(Event.id == item.event_id)
                .values(
                    available_tickets=Event.available_tickets + item.quantity,
                    version=Event.version + 1,
                )
            )
            ev_res = await db.execute(select(Event.available_tickets).where(Event.id == item.event_id))
            avail = ev_res.scalar_one_or_none()
            if avail is not None:
                await sync_event_stock_cache(item.event_id, avail, overwrite=True)
            await delete_reservation_ttl(item.id)
            released_count += 1

    if released_count > 0:
        await db.commit()
        await invalidate_events_cache()
    return released_count


async def get_bookings_for_user(db: AsyncSession, current_user: User) -> list[Booking]:
    query = select(Booking).order_by(Booking.id.desc())
    if current_user.role != "ADMIN":
        query = query.where(Booking.user_id == current_user.id)
    result = await db.execute(query)
    return list(result.scalars().all())
