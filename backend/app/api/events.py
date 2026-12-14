from fastapi import APIRouter, Depends, status
from sqlalchemy.ext.asyncio import AsyncSession
from app.api.deps import get_current_admin
from app.core.database import get_db
from app.models.user import User
from app.schemas.ticket import EventCreate, EventResponse
from app.services import event_service

router = APIRouter(prefix="/api/v1/events", tags=["Events"])


@router.get("", response_model=list[EventResponse])
async def list_events(db: AsyncSession = Depends(get_db)):
    return await event_service.get_all_events(db)


@router.post("", response_model=EventResponse, status_code=status.HTTP_201_CREATED)
async def create_event(
    payload: EventCreate,
    db: AsyncSession = Depends(get_db),
    _: User = Depends(get_current_admin),
):
    return await event_service.create_new_event(db, payload)
