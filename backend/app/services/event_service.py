from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from app.core.redis import (
    get_cached_events,
    invalidate_events_cache,
    set_cached_events,
    sync_event_stock_cache,
)
from app.models.ticket import Event
from app.schemas.ticket import EventCreate


async def get_all_events(db: AsyncSession) -> list[dict]:
    cached = await get_cached_events()
    if cached is not None:
        return cached

    result = await db.execute(select(Event).order_by(Event.id.asc()))
    events = result.scalars().all()
    serialized = [
        {
            "id": e.id,
            "title": e.title,
            "total_tickets": e.total_tickets,
            "available_tickets": e.available_tickets,
            "price": e.price,
        }
        for e in events
    ]
    await set_cached_events(serialized, ttl=60)
    return serialized


async def create_new_event(db: AsyncSession, payload: EventCreate) -> Event:
    event = Event(
        title=payload.title,
        total_tickets=payload.total_tickets,
        available_tickets=payload.total_tickets,
        price=payload.price,
    )
    db.add(event)
    await db.commit()
    await db.refresh(event)
    await sync_event_stock_cache(event.id, event.available_tickets, overwrite=True)
    await invalidate_events_cache()
    return event
