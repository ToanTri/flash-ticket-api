from fastapi import APIRouter, Depends, Header, HTTPException, status
from fastapi.encoders import jsonable_encoder
from sqlalchemy.ext.asyncio import AsyncSession
from app.api.deps import get_current_user
from app.core.database import get_db
from app.core.redis import (
    acquire_idempotency_lock,
    compute_payload_hash,
    enforce_booking_rate_limit,
    release_idempotency_lock,
    save_idempotency_response,
)
from app.models.user import User
from app.schemas.ticket import BookingCreate, BookingResponse, FastTrackBookingResponse
from app.services import booking_service

router = APIRouter(prefix="/api/v1/bookings", tags=["Bookings"])


@router.post("", response_model=BookingResponse, status_code=status.HTTP_201_CREATED)
async def book_ticket(
    payload: BookingCreate,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    payload_hash = ""
    if idempotency_key:
        payload_hash = compute_payload_hash(payload.model_dump())
        cached_resp = await acquire_idempotency_lock(current_user.id, idempotency_key, payload_hash)
        if cached_resp is not None:
            return cached_resp

    try:
        await enforce_booking_rate_limit(current_user.id)
        booking = await booking_service.process_atomic_booking(db, payload, current_user)
        encoded = jsonable_encoder(BookingResponse.model_validate(booking))
        if idempotency_key:
            await save_idempotency_response(current_user.id, idempotency_key, payload_hash, encoded)
        return encoded
    except HTTPException:
        if idempotency_key:
            await release_idempotency_lock(current_user.id, idempotency_key)
        raise
    except Exception:
        if idempotency_key:
            await release_idempotency_lock(current_user.id, idempotency_key)
        raise


@router.post("/fast-track", response_model=FastTrackBookingResponse, status_code=status.HTTP_202_ACCEPTED)
async def fast_track_book_ticket(
    payload: BookingCreate,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    await enforce_booking_rate_limit(current_user.id)
    return await booking_service.process_lua_stream_booking(db, payload, current_user)


@router.post("/flush-stream")
async def trigger_flush_stream(db: AsyncSession = Depends(get_db)):
    persisted = await booking_service.flush_booking_stream(db)
    return {"persisted_bookings": persisted}


@router.post("/{booking_id}/confirm", response_model=BookingResponse)
async def confirm_booking(
    booking_id: int,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return await booking_service.confirm_booking_payment(db, booking_id, current_user)


@router.post("/release-expired")
async def trigger_release_expired(db: AsyncSession = Depends(get_db)):
    released = await booking_service.release_expired_bookings(db)
    return {"released_bookings": released}


@router.get("", response_model=list[BookingResponse])
async def list_bookings(
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return await booking_service.get_bookings_for_user(db, current_user)
