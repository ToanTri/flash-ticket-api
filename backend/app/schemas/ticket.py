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
    user_email: str = Field(..., min_length=5, max_length=150)
    quantity: int = Field(default=1, gt=0, le=5)


class BookingResponse(BaseModel):
    id: int
    event_id: int
    user_email: str
    quantity: int
    status: str
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)
