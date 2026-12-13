from datetime import datetime
from pydantic import BaseModel, ConfigDict, Field


class EventCreate(BaseModel):
    title: str = Field(..., min_length=3, max_length=200)
    total_tickets: int = Field(..., gt=0)
    price: int = Field(..., ge=0)


class EventResponse(BaseModel):
    id: int
    title: str
    total_tickets: int
    available_tickets: int
    price: int

    model_config = ConfigDict(from_attributes=True)


class BookingCreate(BaseModel):
    event_id: int
    quantity: int = Field(default=1, gt=0, le=5)
    hold_seconds: int = Field(default=300, ge=1, le=1800)
    auto_confirm: bool = Field(default=False)


class BookingResponse(BaseModel):
    id: int
    event_id: int
    user_id: int | None = None
    user_email: str
    quantity: int
    status: str
    expires_at: datetime | None = None
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class FastTrackBookingResponse(BaseModel):
    stream_id: str
    event_id: int
    user_email: str
    quantity: int
    status: str
    remaining_ram_stock: int
