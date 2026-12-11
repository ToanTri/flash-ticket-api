from fastapi import APIRouter, Depends, status
from sqlalchemy.ext.asyncio import AsyncSession
from app.core.database import get_db
from app.schemas.ticket import BookingCreate, BookingResponse
from app.services import booking_service

router = APIRouter(prefix="/api/v1/bookings", tags=["Bookings"])


@router.post("", response_model=BookingResponse, status_code=status.HTTP_201_CREATED)
async def book_ticket(payload: BookingCreate, db: AsyncSession = Depends(get_db)):
    return await booking_service.process_atomic_booking(db, payload)


@router.get("", response_model=list[BookingResponse])
async def list_bookings(db: AsyncSession = Depends(get_db)):
    return await booking_service.get_all_bookings(db)
